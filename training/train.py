"""Train one patch (a LoRA) from an export. Runs inside the trainer container
(training/Containerfile, started by training/train.sh), not in Luna.

    python3 train.py --kind gesture --base <model dir or HF id> \
        --train gesture-train.jsonl --out /work/agent/dataset/runs/<name> [--rank 16 ...]

Unsloth, the model loaded in 4 bits so a 9B fits a 16 GB card, a small,
gentle LoRA (rank 16, one to three passes, low learning rate). The loss is
on the last reply only - the one you approved or wrote. Her prompt, your
lines and her earlier replies in the conversation are context: the earlier
ones were never reviewed, so they're never learned from.

The model's own chat template builds every example, the same way
llama-server builds her prompt (--jinja). Whatever the template puts
between "assistant" and the reply (Qwen's empty <think></think> when no
thinking is given) is context too, so a patch never teaches her to skip
thinking.

A tool turn (training/export.py) is built with the tools she was offered,
and the calls she made are learned too: choosing check_email, and with what,
is part of what you approved. The results that came back are context, never
learned: they're the server's words, not hers. A call is only learned where
the template shows it the way she'd write it, after the same opening as a
reply; Qwen drops the thinking from calls before her answer, so there the
calls stay context and only the answer is learned.

Two ways to learn (--method):

  sft   the replies you approved, as replies to give. A thumbs down left at
        that teaches nothing here: there's no "not this" in plain training.
  kto   KTO (Kahneman-Tversky Optimisation, Ethayarajh et al. 2024): every
        line labelled good or bad, separately - no pairs needed - so a
        thumbs down counts. Each reply's log-probability under the patch is
        compared with the model before it (the same model with the LoRA
        switched off: no second copy in memory), and the patch is pushed to
        make good ones likelier and bad ones less likely than the model's
        overall drift (z, a running average of that ratio kept at 0 or
        above). Good and bad are weighted by how many of each there are, so
        a pile of thumbs down doesn't drown the thumbs up.
        The reference log-probabilities are worked out once before training
        (the LoRA starts at zero, so that is the model before the patch).
        Only the reply's (and calls') tokens are scored, the same ones SFT
        learns, so the logits for the rest of the prompt are never made.

A style patch (--kind style) also has lines of plain text, {"text": ...}:
a piece of a book. Every word of it is learned, no chat template around it,
so she picks up how it's written. Its chat examples, mixed in by the export,
are learned as above.

A corpus (--kind corpus, docs/corpus.md) is raw text to keep training the
model on: code, docs, books, anything. Its sections are run together, an
end-of-text token between them, and cut into full blocks of --max-len
tokens, every token learned (packing: no padding, no chat template). The
held-back sections (--test) are scored before and after, as perplexity, to
show it learned the material. --mode says what comes out:

  lora   an adapter, loaded like a patch (rank 128 or more for a corpus)
  merge  the same adapter merged into the model: a new model of its own
  full   every weight trained, no adapter. About 16 bytes of GPU memory a
         parameter (weights, gradients, the optimizer's two): rented GPUs
         for anything but a small model
--embed also trains the embedding and output layers, which helps a corpus
with words and symbols the model rarely saw.

Saves the adapter (safetensors) in --out, or the whole model in --out/merged;
train.sh turns either into a GGUF.
"""
import argparse
import json
import os
import time

MARK = "⁣REPLY⁣"      # a stand-in reply, to find where the template puts it


def reply_prefix(tok):
    """What the template writes after the generation prompt, before the reply."""
    msgs = [{"role": "user", "content": "hi"}]
    prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    full = tok.apply_chat_template(msgs + [{"role": "assistant", "content": MARK}], tokenize=False)
    if not full.startswith(prompt) or MARK not in full:
        raise SystemExit("this model's chat template doesn't extend its own prompt; can't tell where replies start")
    return full[len(prompt):full.index(MARK)]


def encode(tok, messages, prefix, max_len, tools=None):
    """input_ids and labels: -100 everywhere but what she wrote after your
    last message (her answer, and her tool calls where the template keeps
    them whole) and the end of each."""
    def render(msgs, prompt=False):
        return tok.apply_chat_template(msgs, tools=tools or None, tokenize=False,
                                       add_generation_prompt=prompt)

    full = render(messages)
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=None)
    if last_user is None or messages[-1].get("role") != "assistant":
        return None
    spans = []
    for k in range(last_user + 1, len(messages)):
        if messages[k].get("role") != "assistant":
            continue
        context = render(messages[:k], prompt=True)
        if k == len(messages) - 1:               # her answer: always, or the example's no use
            if not full.startswith(context + prefix):
                return None
            spans.append((len(context) + len(prefix), len(full)))
            continue
        done = render(messages[:k + 1])
        # a call, learned only where it's written as she would write it
        if full.startswith(done) and done.startswith(context + prefix) and len(done) > len(context + prefix):
            spans.append((len(context) + len(prefix), len(done)))
    # the pieces tokenized apart, so every line between learned and not is exact
    ids, labels, at = [], [], 0
    for start, end in spans:
        if start < at:
            return None
        before = tok(full[at:start], add_special_tokens=False).input_ids
        mine = tok(full[start:end], add_special_tokens=False).input_ids
        ids += before + mine
        labels += [-100] * len(before) + mine
        at = end
    if len(ids) > max_len:
        return None
    return {"input_ids": ids, "labels": labels}


def encode_text(tok, text, max_len):
    """A piece of a book: every token learned, cut to max_len, ending in the
    end-of-text token so a piece doesn't run on into the next."""
    ids = tok(text, add_special_tokens=True).input_ids[:max_len - 1]
    if tok.eos_token_id is not None:
        ids = ids + [tok.eos_token_id]
    return {"input_ids": ids, "labels": list(ids)}


def pack(docs, path, eos=None):
    """Token lists (one a document) run together, eos between them, written to
    path as 32-bit numbers: a big corpus is never held in memory as Python
    lists. Returns how many tokens were written."""
    from array import array

    n = 0
    with open(path, "wb") as f:
        for ids in docs:
            buf = array("I", ids)
            if eos is not None:
                buf.append(eos)
            buf.tofile(f)
            n += len(buf)
    return n


class Blocks:
    """The packed tokens (pack) as training blocks of `block` tokens, read
    from the file as they're needed. A last block shorter than an eighth of
    that is left out (too little to be worth a step)."""

    def __init__(self, path, block):
        import numpy as np

        self.block = block
        self.tokens = np.memmap(path, dtype=np.uint32, mode="r") if os.path.getsize(path) else np.zeros(0, np.uint32)
        full, rest = divmod(len(self.tokens), block)
        self.n = full + (1 if rest >= max(1, block // 8) else 0)

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        if not 0 <= i < self.n:
            raise IndexError(i)
        return {"input_ids": [int(t) for t in self.tokens[i * self.block:(i + 1) * self.block]]}


def collate(features):
    """Blocks into a batch: every token learned, a shorter last block padded
    with nothing learned there."""
    import torch

    n = max(len(f["input_ids"]) for f in features)
    ids = [f["input_ids"] + [0] * (n - len(f["input_ids"])) for f in features]
    labels = [f["input_ids"] + [-100] * (n - len(f["input_ids"])) for f in features]
    mask = [[1] * len(f["input_ids"]) + [0] * (n - len(f["input_ids"])) for f in features]
    return {"input_ids": torch.tensor(ids), "labels": torch.tensor(labels), "attention_mask": torch.tensor(mask)}


def read_texts(path):
    """The "text" of every line in an export file, one at a time (nothing when there's no file)."""
    if not path or not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                if row.get("text"):
                    yield row["text"]


WINDOW = 1024            # tokens scored at a time: a 4096-token block's logits over a big vocabulary are gigabytes


def heldout(model, blocks, most=64, window=WINDOW):
    """(mean loss a token, perplexity) on held-back blocks, scored a window at
    a time: lower after training is the material learned. At most `most`
    blocks, so it's quick."""
    import math

    import torch

    if not len(blocks):
        return None, None
    model.eval()
    total, count = 0.0, 0
    with torch.no_grad():
        for b in range(min(most, len(blocks))):
            seq = blocks[b]["input_ids"]
            for at in range(0, len(seq), window):
                part = seq[at:at + window]
                if len(part) < 2:
                    continue
                ids = torch.tensor([part], device=model.device)
                loss = model(input_ids=ids, labels=ids).loss
                total, count = total + float(loss) * (len(part) - 1), count + len(part) - 1
    model.train()
    if not count:
        return None, None
    mean = total / count
    return round(mean, 4), round(math.exp(min(mean, 50)), 2)


def merge(base, adapter, where, tok):
    """The adapter merged into the full-size model, on the CPU, from BASE's own
    16-bit weights: training loaded them in 4 bits, and merging into those
    would bake the 4-bit rounding into the new model. Needs about two bytes a
    parameter of memory (swap counts). Refuses when the adapter didn't attach."""
    import torch
    from peft import PeftModel
    import transformers

    model = None
    for name in ("AutoModelForCausalLM", "AutoModelForImageTextToText"):
        cls = getattr(transformers, name, None)
        if cls is None:
            continue
        try:
            model = cls.from_pretrained(base, torch_dtype=torch.bfloat16, device_map="cpu", low_cpu_mem_usage=True)
            break
        except (ValueError, KeyError):
            continue
    if model is None:
        raise SystemExit(f"couldn't load {base} to merge into: the adapter is in {adapter}, use CORPUS_MODE=lora")
    model = PeftModel.from_pretrained(model, adapter)
    trained = sum(1 for n, p in model.named_parameters() if "lora_B" in n and float(p.abs().sum()) > 0)
    if not trained:
        raise SystemExit("the adapter didn't attach to the full-size model (its layer names differ): nothing "
                         f"was merged. The adapter is in {adapter}; use CORPUS_MODE=lora")
    model = model.merge_and_unload()
    model.save_pretrained(where, safe_serialization=True)
    tok.save_pretrained(where)
    print(f"merged {trained} adapter layers into {where}")


def _settings(a, n):
    """The trainer's settings, kept to the ones this transformers has: version 5
    dropped warmup_ratio ("unexpected keyword argument"), and the image takes
    whatever version is current when it's built. The warm-up is given in steps,
    which every version takes: 5% of the run, at least one."""
    import inspect
    import math

    from transformers import TrainingArguments

    steps = max(1, math.ceil(n / max(1, a.accum)) * math.ceil(a.epochs))
    want = dict(per_device_train_batch_size=1, gradient_accumulation_steps=a.accum,
                num_train_epochs=a.epochs, learning_rate=a.lr, lr_scheduler_type="cosine",
                warmup_steps=max(1, round(steps * 0.05)), weight_decay=0.01, logging_steps=5,
                optim="adamw_torch", output_dir=os.path.join(a.out, "checkpoints"), save_strategy="no",
                report_to="none", seed=3407, remove_unused_columns=False,
                **({"max_steps": a.max_steps} if getattr(a, "max_steps", 0) else {}))
    known = inspect.signature(TrainingArguments.__init__).parameters
    dropped = sorted(k for k in want if k not in known)
    if dropped:
        print(f"(this transformers has no {', '.join(dropped)}: left at its default)")
    return {k: v for k, v in want.items() if k in known}


# --- KTO ------------------------------------------------------------------
# The loss on its own, so it can be checked without a model: a good reply's
# term is 1 - sigmoid(beta * (r - z)), a bad one's 1 - sigmoid(beta * (z - r)),
# r being log pi_patch(reply) - log pi_before(reply).
def kto_loss(policy, ref, good, z, beta, w_good, w_bad):
    """(loss, rewards): policy and ref are the replies' summed log-probabilities
    (tensors, one per line), good a bool tensor, z the reference point."""
    import torch

    r = policy - ref
    good_term = 1 - torch.sigmoid(beta * (r - z))
    bad_term = 1 - torch.sigmoid(beta * (z - r))
    loss = torch.where(good, w_good * good_term, w_bad * bad_term)
    return loss.mean(), (beta * r).detach()


def kto_weights(n_good, n_bad):
    """(w_good, w_bad): KTO wants w_good*n_good / (w_bad*n_bad) between 1 and
    4/3 (the paper's advice); 1 keeps it level whichever there's more of."""
    if not n_good or not n_bad:
        return 1.0, 1.0
    return 1.0, round(min(20.0, max(0.05, n_good / n_bad)), 4)


def reply_logps(model, input_ids, labels, attention_mask=None):
    """The summed log-probability of the learned tokens (labels != -100), one
    per line, with logits made only where they're needed."""
    import torch

    target = labels[:, 1:]
    head = model.get_output_embeddings() if hasattr(model, "get_output_embeddings") else None
    out = []
    for i in range(input_ids.shape[0]):
        pos = (target[i] != -100).nonzero().squeeze(-1)          # position p predicts token p+1
        kwargs = dict(input_ids=input_ids[i:i + 1])
        if attention_mask is not None:
            kwargs["attention_mask"] = attention_mask[i:i + 1]
        # Logits only at the reply's positions: a whole 8k-token prompt's
        # logits over a 250k-word vocabulary are gigabytes. logits_to_keep asks
        # for that; a model (or Unsloth's version of one) that ignores it still
        # gets its output layer fed just those positions, by this hook.
        seq = input_ids.shape[1]

        def only_reply(_module, args, pos=pos, seq=seq):
            hidden = args[0]
            return (hidden[:, pos],) + tuple(args[1:]) if hidden.dim() == 3 and hidden.shape[1] == seq else None
        hook = head.register_forward_pre_hook(only_reply) if head is not None else None
        try:
            try:
                logits = model(**kwargs, logits_to_keep=pos).logits
            except TypeError:                                     # a model without logits_to_keep
                logits = model(**kwargs).logits
        finally:
            if hook is not None:
                hook.remove()
        if logits.shape[1] != pos.shape[0]:
            logits = logits[:, pos]
        logp = logits.float().log_softmax(-1).gather(-1, target[i, pos].view(1, -1, 1)).squeeze(-1)
        out.append(logp.sum())
    return torch.stack(out)


def pad_batch(features, pad_id):
    """Rows of different lengths to one batch: input_ids padded with pad_id,
    labels with -100, and the KTO fields passed through as tensors."""
    import torch

    n = max(len(f["input_ids"]) for f in features)
    batch = {"input_ids": torch.tensor([f["input_ids"] + [pad_id] * (n - len(f["input_ids"])) for f in features]),
             "labels": torch.tensor([f["labels"] + [-100] * (n - len(f["labels"])) for f in features]),
             "attention_mask": torch.tensor([[1] * len(f["input_ids"]) + [0] * (n - len(f["input_ids"]))
                                             for f in features])}
    for key in ("good", "ref"):
        if key in features[0]:
            batch[key] = torch.tensor([f[key] for f in features])
    return batch


def kto_trainer(Trainer):
    """A transformers Trainer that learns by KTO (batches of one, like the SFT run)."""
    import torch

    class KTOTrainer(Trainer):
        def __init__(self, *args, beta=0.1, w_good=1.0, w_bad=1.0, **kwargs):
            super().__init__(*args, **kwargs)
            # the loss is already one number per step: averaged over the
            # accumulated steps like the SFT loss, not summed (a model whose
            # forward takes **kwargs otherwise skips that division)
            self.model_accepts_loss_kwargs = False
            self.beta, self.w_good, self.w_bad = beta, w_good, w_bad
            self.z = 0.0                      # running average of r, kept at 0 or above
            self.seen = {"good": [], "bad": []}

        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
            policy = reply_logps(model, inputs["input_ids"], inputs["labels"], inputs.get("attention_mask"))
            ref = inputs["ref"].to(policy.device, policy.dtype)
            good = inputs["good"].to(policy.device).bool()
            loss, rewards = kto_loss(policy, ref, good, max(0.0, self.z), self.beta, self.w_good, self.w_bad)
            r = (policy - ref).detach().float().mean().item()
            self.z = 0.95 * self.z + 0.05 * r
            for g, reward in zip(good.tolist(), rewards.float().tolist()):
                self.seen["good" if g else "bad"].append(reward)
            return (loss, {"rewards": rewards}) if return_outputs else loss

        def summary(self, last=50):
            """The average reward of the last good and bad lines: good above bad is learning."""
            mean = lambda xs: round(sum(xs[-last:]) / len(xs[-last:]), 4) if xs else None
            return {"reward_good": mean(self.seen["good"]), "reward_bad": mean(self.seen["bad"]),
                    "z": round(self.z, 4)}

    return KTOTrainer


def train_corpus(a, model, tok):
    """Raw text, packed into blocks, every token learned; scored on the
    held-back sections before and after."""
    from transformers import Trainer, TrainingArguments

    def blocks(path, name):
        if not path or not os.path.exists(path):
            return [], 0
        out = os.path.join(a.out, f"{name}.tokens")
        n = pack((tok(t, add_special_tokens=False).input_ids for t in read_texts(path)), out, tok.eos_token_id)
        return Blocks(out, a.max_len), n

    rows, tokens = blocks(a.train, "train")
    test, _ = blocks(a.test, "test")
    if not len(rows):
        raise SystemExit("nothing to train on: the corpus is too short for one block (lower CORPUS_BLOCK)")
    print(f"corpus: {tokens:,} tokens in {len(rows)} blocks of up to {a.max_len}, "
          f"{len(test)} held-back blocks to score; mode {a.mode}"
          + (f", rank {a.rank}" if a.mode != "full" else "") + (", embeddings too" if a.embed else ""))
    before = heldout(model, test)
    if before[0] is not None:
        print(f"held-back text before: loss {before[0]}, perplexity {before[1]}")
    args = TrainingArguments(**_settings(a, len(rows)))
    trainer = None
    if a.embed and a.mode != "full":
        # the embedding and output layers learn at a tenth of the rate: they're the
        # whole vocabulary, and a full-rate step there unsettles everything after
        try:
            from unsloth import UnslothTrainer, UnslothTrainingArguments
            known = UnslothTrainingArguments.__init__.__code__.co_varnames
            extra = {"embedding_learning_rate": a.lr / 10} if "embedding_learning_rate" in known else {}
            trainer = UnslothTrainer(model=model, train_dataset=rows, data_collator=collate,
                                     args=UnslothTrainingArguments(**_settings(a, len(rows)), **extra))
        except ImportError:
            print("(this Unsloth has no UnslothTrainer: the embeddings learn at the same rate)")
    trainer = trainer or Trainer(model=model, train_dataset=rows, args=args, data_collator=collate)
    stats = trainer.train()
    after = heldout(model, test)
    if after[0] is not None:
        print(f"held-back text after: loss {after[0]}, perplexity {after[1]} (lower is the material learned)")

    where = os.path.join(a.out, "merged")
    if a.mode == "full":
        model.save_pretrained(where)
        tok.save_pretrained(where)
    else:
        model.save_pretrained(a.out)                     # the adapter (merge: merged from here, below)
        tok.save_pretrained(a.out)
    with open(os.path.join(a.out, "luna-patch.json"), "w", encoding="utf-8") as f:
        json.dump({"kind": "corpus", "mode": a.mode, "base": a.base, "tokens": tokens, "blocks": len(rows),
                   "held_back_blocks": len(test), "rank": a.rank if a.mode != "full" else None,
                   "embed": bool(a.embed), "epochs": a.epochs, "lr": a.lr, "max_len": a.max_len,
                   "before": {"loss": before[0], "perplexity": before[1]},
                   "after": {"loss": after[0], "perplexity": after[1]},
                   **({"max_steps": a.max_steps} if a.max_steps else {}),
                   "loss": round(float(stats.training_loss), 4),
                   "trained": time.strftime("%Y-%m-%dT%H:%M:%S")}, f, indent=1)
    for name in ("train", "test"):                       # the packed tokens: rebuilt every run
        try:
            os.remove(os.path.join(a.out, f"{name}.tokens"))
        except OSError:
            pass
    if a.mode == "merge":
        merge(a.base, a.out, where, tok)
    print(f"done: {len(rows)} blocks, final loss {stats.training_loss:.4f}, "
          + ("adapter in " + a.out if a.mode == "lora" else "model in " + where))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kind", required=True)
    p.add_argument("--base", required=True, help="the full-size (safetensors) version of the model Luna runs")
    p.add_argument("--train", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--epochs", type=float, default=2)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--max-len", type=int, default=16384)
    p.add_argument("--accum", type=int, default=8)
    p.add_argument("--load-4bit", type=int, default=1)
    p.add_argument("--method", choices=("sft", "kto"), default="sft")
    p.add_argument("--beta", type=float, default=0.1, help="KTO: how far the patch may move from the model")
    p.add_argument("--max-steps", type=int, default=0, help="stop after this many steps (a dry run); 0: the whole run")
    p.add_argument("--test", default="", help="a corpus's held-back sections, scored before and after")
    p.add_argument("--mode", choices=("lora", "merge", "full"), default="lora",
                   help="a corpus: an adapter, the adapter merged into the model, or every weight trained")
    p.add_argument("--embed", type=int, default=0, help="a corpus: train the embedding and output layers too")
    a = p.parse_args()
    corpus = a.kind == "corpus"
    if a.mode != "lora" and not corpus:
        raise SystemExit("--mode merge or full is for a corpus; a patch is always an adapter")

    if a.method == "kto":
        # Unsloth hands back no logits while training (its loss doesn't need
        # them); KTO scores the reply's tokens itself
        os.environ["UNSLOTH_RETURN_LOGITS"] = "1"
    # Unsloth patches transformers as it's imported: first
    from unsloth import FastModel
    from datasets import Dataset
    from transformers import DataCollatorForSeq2Seq, Trainer, TrainingArguments

    full = a.mode == "full"
    model, tokenizer = FastModel.from_pretrained(
        a.base, max_seq_length=a.max_len, load_in_4bit=bool(a.load_4bit) and not full, full_finetuning=full,
        # every weight training: recompute activations rather than keep them (the adapter's setting does this otherwise)
        **({"use_gradient_checkpointing": "unsloth"} if full else {}))
    if not full:
        peft = dict(r=a.rank, lora_alpha=a.rank, lora_dropout=0, bias="none",
                    finetune_vision_layers=False, finetune_language_layers=True,
                    finetune_attention_modules=True, finetune_mlp_modules=True,
                    use_gradient_checkpointing="unsloth", random_state=3407)
        if a.embed:
            # the usual layers named outright, plus the input and output embeddings (continued pretraining)
            peft["target_modules"] = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj",
                                      "down_proj", "embed_tokens", "lm_head"]
        try:
            model = FastModel.get_peft_model(model, **peft)
        except TypeError as e:
            raise SystemExit(f"this Unsloth won't take that adapter ({e}); try without EMBED") from None
    tok = getattr(tokenizer, "tokenizer", tokenizer)       # a vision model's processor wraps it
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    if corpus:
        return train_corpus(a, model, tok)

    prefix = reply_prefix(tok)
    rows, too_long, odd, texts, skipped = [], 0, 0, 0, 0
    with open(a.train, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if "text" in row:                       # a style patch's piece of text
                rows.append(encode_text(tok, row["text"], a.max_len))
                texts += 1
                continue
            good = row.get("label") is not False
            if not good and a.method != "kto":      # a reply not to give: nothing plain training can do with it
                skipped += 1
                continue
            r = encode(tok, row["messages"], prefix, a.max_len, row.get("tools"))
            if r is None:
                n = len(tok(tok.apply_chat_template(row["messages"], tools=row.get("tools") or None,
                                                    tokenize=False),
                            add_special_tokens=False).input_ids)
                too_long, odd = too_long + (n > a.max_len), odd + (n <= a.max_len)
            else:
                rows.append(dict(r, good=good) if a.method == "kto" else r)
    n_good = sum(1 for r in rows if r.get("good", True))
    n_bad = len(rows) - n_good
    print(f"{len(rows)} examples to train on{f' ({texts} of them text)' if texts else ''}"
          + (f" ({n_good} replies to give, {n_bad} not to give)" if a.method == "kto" else "")
          + f"; left out: {too_long} longer than {a.max_len} tokens, {odd} the template wouldn't split cleanly"
          + (f", {skipped} thumbs down (plain training can't use them: --method kto can)" if skipped else ""))
    if not rows:
        raise SystemExit("nothing to train on")
    if a.method == "kto" and not (n_good and n_bad):
        raise SystemExit("KTO needs replies to give and not to give; with only one kind, use --method sft")

    args = TrainingArguments(**_settings(a, len(rows)))
    extra = {}
    if a.method == "kto":
        import torch

        # the model before the patch: the LoRA starts at zero, so scoring every
        # line now, once, is scoring them with the patch switched off
        model.eval()
        with torch.no_grad():
            for r in rows:
                ids = torch.tensor([r["input_ids"]], device=model.device)
                r["ref"] = float(reply_logps(model, ids, torch.tensor([r["labels"]], device=model.device))[0])
        model.train()
        w_good, w_bad = kto_weights(n_good, n_bad)
        print(f"KTO: beta {a.beta}, weights {w_good} for a reply to give, {w_bad} for one not to give")
        trainer = kto_trainer(Trainer)(
            model=model, train_dataset=Dataset.from_list(rows), args=args,
            data_collator=lambda feats: pad_batch(feats, tok.pad_token_id),
            beta=a.beta, w_good=w_good, w_bad=w_bad)
    else:
        trainer = Trainer(
            model=model, train_dataset=Dataset.from_list(rows), args=args,
            data_collator=DataCollatorForSeq2Seq(tok, padding=True, label_pad_token_id=-100))
    stats = trainer.train()
    if a.method == "kto":
        extra = trainer.summary()
        print(f"KTO: rewards over the last lines, replies to give {extra['reward_good']}, "
              f"not to give {extra['reward_bad']} (the first above the second is it learning)")

    model.save_pretrained(a.out)
    tok.save_pretrained(a.out)
    with open(os.path.join(a.out, "luna-patch.json"), "w", encoding="utf-8") as f:
        json.dump({"kind": a.kind, "base": a.base, "examples": len(rows), "text_pieces": texts,
                   "left_out": too_long + odd,
                   "rank": a.rank, "epochs": a.epochs, "lr": a.lr, "max_len": a.max_len,
                   "method": a.method,
                   **({"beta": a.beta, "good": n_good, "bad": n_bad, **extra} if a.method == "kto" else {}),
                   **({"max_steps": a.max_steps} if a.max_steps else {}),
                   "loss": round(float(stats.training_loss), 4),
                   "trained": time.strftime("%Y-%m-%dT%H:%M:%S")}, f, indent=1)
    print(f"done: {len(rows)} examples, final loss {stats.training_loss:.4f}, adapter in {a.out}")


if __name__ == "__main__":
    main()
