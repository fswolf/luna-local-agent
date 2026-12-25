// Clothes in plain words (portrait.js; outfits.js does the taking off).
//
// clothesAsked(text)   what you said: "take off your top", "strip", "lose the
//                      tie", "put your shirt back on", "get dressed"
// clothesActed(text)   what she wrote in an action: *slips her top off*,
//                      *pulls her shirt back on*, (gets dressed), and in the
//                      first person: *unhooks my bra*, *slips out of my shorts*
//
// Both answer the same way, or null:
//   { wear: 'dressed' | 'underwear' | 'bare' }   everything on, down to her
//                                          underwear, or everything off
//   { off: [pieces] } / { on: [pieces] }   pieces by the labels outfits.js knows:
//                                          'top', 'tie', 'bottoms', 'shoes', 'socks',
//                                          (a dress is top and bottoms both)
//                                          'bra', 'panties' ("your shoes and socks" is
//                                          both; "your underwear" is bra and panties)
// Both take the model's own piece labels too (outfits.js pieces()): a piece
// it calls something this list doesn't know (a jacket, a cape) is found by
// that name.
//
// wearAsked(text, {outfits, sets})   asked for an outfit or underwear set by
//                      its name: "put on your nightgown", "wear the ocean set",
//                      "change into your cherry underwear" -> { outfit } or { set }
//
// "Strip" and "undress" mean down to her underwear; "naked" and "nude" mean
// everything, which only does more than that on a model whose underwear is
// its own pieces (outfits.js). The same rules either way (portrait.js clothes()).

const PIECES = [
  // a dress is both: a one-piece model (Sora) has only a top, a model with a skirt both
  ['top', /\b(?:top|shirt|blouse|t-?shirt|tee|jacket|vest|sweater|hoodie|dress|sundress|gown|frock)\b/],
  ['tie', /\b(?:tie|necktie|collar)\b/],
  ['bottoms', /\b(?:bottoms|shorts|skirt|pants|trousers|jeans|dress|sundress|gown|frock)\b/],
  ['shoes', /\b(?:shoes|boots|sneakers|heels)\b/],
  ['socks', /\b(?:socks|stockings|tights)\b/],
  // "gown" above is a whole word, so a nightgown is only this
  ['nightgown', /\b(?:nightgown|nightie|nighty|negligee|nightdress|night\s+dress)\b/],
  ['bra', /\b(?:bra|bralette|underwear|undies|lingerie)\b/],
  ['panties', /\b(?:panties|knickers|thong|briefs|underwear|undies|lingerie)\b/],
];
const ALL = /\b(?:clothes|outfit|everything|it all|uniform)\b/;

// PIECES, and the model's own labels it doesn't cover, each as a whole word
function known(labels) {
  const extra = [...new Set([].concat(labels || []).map(l => String(l).replace(/ \d+$/, '').toLowerCase()))]
    .filter(l => /^[a-z][a-z0-9 _-]{0,23}$/.test(l) && !PIECES.some(([name]) => name === l))
    .map(l => [l, new RegExp(String.raw`\b${l.replace(/[-_ ]/g, '[-_ ]')}\b`)]);
  return extra.length ? [...PIECES, ...extra] : PIECES;
}
// every piece named, in order; 'all' for "clothes", "everything"
// (the model's own label first: its "jacket" is that piece, not her top as well)
function piecesIn(t, list = PIECES) {
  const own = list.slice(PIECES.length).filter(([, re]) => re.test(t));
  for (const [, re] of own) t = t.replace(new RegExp(re.source, 'g'), ' ');
  const out = [...PIECES.filter(([, re]) => re.test(t)), ...own].map(([name]) => name);
  return out.length ? out : ALL.test(t) ? ['all'] : [];
}
const answer = (dir, pieces) =>
  pieces[0] === 'all' ? { wear: dir === 'off' ? 'underwear' : 'dressed' } : pieces.length ? { [dir]: pieces } : null;
// the words after "your": "top", "shoes and socks", "top, tie and skirt"
const W = "[a-z-]+(?:\\s*(?:,|and|&)\\s*(?:your\\s+|ur\\s+|her\\s+|the\\s+)?[a-z-]+){0,2}";
const re = src => new RegExp(src.replace(/W/g, W));

// what you say
// "strip" on its own only as something asked: "strip", "strip for me",
// "can you strip" - not "the comic strip" or "strip tease"
const STRIP = /(?:^|[.!?,;]\s*|\b(?:you|please|now|and|then|can|could|will|would|gonna|wanna|go|to)\s+)strip(?:\s+(?:down|off))?\b(?!\s*(?:tease|club|mall|steak|light|search))|\b(?:undress|get\s+undressed|take\s+(?:it\s+)?(?:all|everything)\s+off|down\s+to\s+(?:your|ur)\s+(?:underwear|undies|bra|panties))\b/;
const NAKED = /\b(?:get|go|be|strip)\s+(?:completely\s+|totally\s+|all\s+the\s+way\s+)?(?:naked|nude|bare)\b|\b(?:naked|nude)\s+for\s+me\b/;
const DRESS = /\b(?:get\s+dressed|dress\s+(?:up|back\s+up)|put\s+(?:your|ur|some)\s+clothes\s+(?:back\s+)?on|clothes\s+back\s+on|cover\s+up)\b/;
// "your" may be left out ("take off dress"), and "take of your dress" is a typo for off
const D = String.raw`(?:(?:your|ur|that|the|this)\s+)?`;
const OFF_ASK = re(String.raw`\b(?:take|pull|slip|peel|get|kick)\s+${D}(W)\s*off\b|\b(?:take|pull|slip|peel|get|kick)\s+of{1,2}\s+${D}(W)|\b(?:remove|lose|ditch|drop)\s+${D}(W)`);
const ON_ASK = re(String.raw`\b(?:put|pull|slip|get)\s+${D}(W)\s+(?:back\s+)?on\b|\b(?:put|pull|slip)\s+(?:back\s+)?on\s+${D}(W)`);

export function clothesAsked(text, labels) {
  const t = String(text || '').toLowerCase().replace(/[’`]/g, "'");
  const list = known(labels);
  if (/\b(?:don'?t|do not|never|keep)\b/.test(t)) return null;      // "don't take your top off", "keep your shirt on"
  if (DRESS.test(t)) return { wear: 'dressed' };
  if (NAKED.test(t)) return { wear: 'bare' };
  if (STRIP.test(t)) return { wear: 'underwear' };
  let m = t.match(ON_ASK);
  if (m) return answer('on', piecesIn(m.slice(1).filter(Boolean).join(' '), list));
  m = t.match(OFF_ASK);
  if (m) return answer('off', piecesIn(m.slice(1).filter(Boolean).join(' '), list));
  return null;
}

// An outfit or set by its name ("put on your nightgown", "wear your ocean
// underwear", "change into the cherry set", "put your nightie on"). A set's
// name only counts with a word saying it's underwear, or on its own: "put on
// your white shirt" isn't the white set. Not a question ("are you wearing
// your nightgown?"), unless it's asking her to ("can you put on...").
const ALIAS = { nightie: 'nightgown', nighty: 'nightgown', negligee: 'nightgown', nightdress: 'nightgown' };
const WEAR = /\b(?:put\s+on|wear|change\s+(?:into|to)|switch\s+(?:in)?to|slip\s+into|get\s+into|try\s+on)\s+([^.!?;]{1,60})|\b(?:put|slip|get)\s+([^.!?;]{1,40}?)\s+on\b/;
const SETWORD = /\b(?:set|underwear|undies|lingerie|bra|panties|ones?|pair)\b/;
export function wearAsked(text, names = {}) {
  const t = String(text || '').toLowerCase().replace(/[’`]/g, "'");
  if (/\b(?:don'?t|do not|never|keep)\b/.test(t)) return null;
  if (t.includes('?') && !/\b(?:can|could|will|would)\s+you\b|\bplease\b/.test(t)) return null;
  const m = t.match(WEAR);
  if (!m) return null;
  let rest = (m[1] || m[2] || '').trim();
  for (const [a, n] of Object.entries(ALIAS)) rest = rest.replace(new RegExp(String.raw`\b${a}\b`, 'g'), n);
  const esc = x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/[-_]/g, '[-_ ]');
  const pick = list => [].concat(list || []).map(String)
    .filter(n => new RegExp(String.raw`(?<![a-z0-9])${esc(n.toLowerCase())}(?![a-z0-9])`).test(rest))
    .sort((a, b) => b.length - a.length)[0];
  const outfit = pick(names.outfits);
  if (outfit) return { outfit };
  const set = pick(names.sets);
  const bare = rest.replace(/^(?:your|ur|the|my|that|this)\s+/, '').replace(/\s+(?:back|now|please|for me)\b.*$/, '');
  if (set && (SETWORD.test(rest) || bare === set.toLowerCase())) return { set };
  return null;
}

// what she writes, about herself: in the third person (*slips her top off*,
// *takes off her tie*) or the first, the way she writes in a roleplay
// (*slips out of my shorts*, *unhooks my bra*, *slides the top off over my head*)
const S = "s?";                               // takes / take
const HER = "(?:her|my)";                     // whose: hers either way
const ANY = "(?:her|my|the)";                 // "the top" too, where the verb says enough
const V_OFF = `(?:take|pull|slip|slide|peel|shrug|wriggle|tug|kick)${S}`;
const her = src => re(src.replace(/HER/g, HER).replace(/ANY/g, ANY).replace(/VOFF/g, V_OFF));
const HER_STRIP = her(String.raw`\b(?:strips|undress(?:es)?|gets?\s+undressed|strip${S}\s+(?:down|off)|down\s+to\s+HER\s+(?:underwear|undies|bra))\b`);
const HER_NAKED = her(String.raw`\b(?:get|strip)${S}\s+(?:completely\s+|all\s+the\s+way\s+)?(?:naked|nude|bare)\b`);
const HER_DRESS = her(String.raw`\b(?:gets?\s+dressed|dresses|puts?\s+HER\s+clothes\s+(?:back\s+)?on)\b`);
// "off" has to be there: *tugs her skirt down* is fixing it, not taking it off
const HER_OFF = her(String.raw`\bVOFF\s+off\s+ANY\s+(W)|\bVOFF\s+ANY\s+(W)\s+off\b|\b(?:remove|shed|unhook|unclasp|unfasten)${S}\s+ANY\s+(W)|\b(?:slip|slide|wriggle|step|shimmy|shimmie)${S}\s+out\s+of\s+ANY\s+(W)|\bpull${S}\s+HER\s+(W)\s+(?:up\s+)?over\s+HER\s+head|\blet${S}\s+ANY\s+(W)\s+(?:fall|drop)\b`);
// "back": *pulls my panties back into place*, *pulls her shorts back up* - after they were off
const HER_ON = her(String.raw`\b(?:put|pull|slip|tug)${S}\s+ANY\s+(W)\s+(?:back\s+)?on\b|\b(?:put|pull|slip)${S}\s+(?:back\s+)?on\s+ANY\s+(W)|\b(?:pull|tug|slip)${S}\s+ANY\s+(W)\s+back\s+(?:up|into\s+place)\b`);

const GONE = new RegExp(String.raw`\b(?:slips?|slides?|falls?|drops?|pools?|crumples?)\s+(?:down\s+)?(?:to|onto|on|around|at)\s+(?:the\s+floor|(?:my|her)\s+(?:feet|ankles))\b|\bpull(?:s|ing)?\s+it\s+(?:off|up\s+over\s+(?:my|her)\s+head|down\s+(?:over|past|off)\s+(?:my|her)\s+(?:shoulders|hips))|\blet(?:s|ting)?\s+it\s+(?:slide|slip|fall|drop)\b|\bunclasp(?:s|ing)?\b|\bunzip(?:s|ping)?\b|\bstep(?:s|ping)?\s+out\s+of\s+it\b`);

// Not hers: what she does to you (*watches you undress*, *helps you get
// undressed*, *pulls the shirt off you*), in the first person as much as the third.
const ABOUT_YOU = /\byou\s+(?:undress|get\s+undressed|strip|get\s+naked)\b|\b(?:off|from|out\s+of)\s+(?:of\s+)?(?:you|him|your|his)\b/;
// Not yet, or not at all: *doesn't take her top off*, *don't take my top off yet*,
// *starts to take off her top*, *about to slip my bra off*
const NOT_NOW = /\b(?:doesn'?t|does not|don'?t|do not|won'?t|will not|not yet|keeps?|refuses?|teases?|pretends?|almost|starts?\s+to|starting\s+to|about\s+to|going\s+to|gonna|wants?\s+to|thinks?\s+about)\b/;

export function clothesActed(text, labels) {
  const t = String(text || '').toLowerCase().replace(/[’`]/g, "'");
  const list = known(labels);
  if (NOT_NOW.test(t) || ABOUT_YOU.test(t)) return null;
  if (HER_DRESS.test(t)) return { wear: 'dressed' };
  if (HER_NAKED.test(t)) return { wear: 'bare' };
  if (HER_STRIP.test(t)) return { wear: 'underwear' };
  let m = t.match(HER_ON);
  if (m) return answer('on', piecesIn(m.slice(1).filter(Boolean).join(' '), list));
  m = t.match(HER_OFF);
  if (m) {
    const pieces = piecesIn(m.slice(1).filter(Boolean).join(' '), list);
    if (pieces.length) return answer('off', pieces);
  }
  // the way a longer action says it: the piece named once, then "pull it down over my
  // shoulders", "letting it slide down", "it falls to the floor", "unzips it"
  // (hers: "the dress", "my dress", "her pink dress" - never "your shirt")
  const named = list.filter(([, r]) => new RegExp(String.raw`\b(?:her|my|the|this)\s+(?:[a-z-]+\s+)?` + r.source.replace(/^\\b/, '')).test(t)).map(([name]) => name);
  if (named.length && GONE.test(t)) return { off: named };
  return null;
}
