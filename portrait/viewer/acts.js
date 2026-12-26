// The actions in a reply as it streams in: *hugs you*, *waves*.
//
//   const acts = createActs();
//   acts.feed('*hugs') -> [], acts.feed(' you* hi') -> ['hugs you']
//   acts.reset()       a new turn
//
// Read from the start of each line, never from the middle of one, so what's said
// between two actions isn't taken for one, however long they are. The star that
// opens an action has the word right after it and none before it: a stray star
// ("~gasp* Hello") opens nothing. **Bold** and ``` code don't count. The same
// rules as life/gestures.py actions(), which reads them on the server.
const ACT = /(?<![\p{L}\p{N}_*])\*(?=[^\s*])([^*]*[^\s*])\*(?![\p{L}\p{N}_*])/gu;

export function createActs() {
  let line = '', read = 0, code = false;
  return {
    reset() { line = ''; read = 0; code = false; },
    feed(s) {
      const out = [];
      String(s).split('\n').forEach((part, i) => {
        if (i) {
          if ((line.match(/```/g) || []).length % 2) code = !code;
          line = ''; read = 0;
        }
        line += part;
        if (!part.includes('*')) return;
        const shown = ((code ? '```' : '') + line).replace(/\*\*|```.*?(?:```|$)/g, '');
        const found = [...shown.matchAll(ACT)].map(m => m[1]);
        out.push(...found.slice(read));
        read = Math.max(read, found.length);
      });
      return out;
    },
  };
}
