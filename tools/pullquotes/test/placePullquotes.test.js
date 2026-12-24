'use strict';

const assert = require('assert');
const { placeCards } = require('../place-pullquotes');

const card = alt => `<figure>\n  <img class="oat-pullquote" src="https://x/d-pullquote-a.png" width="600" alt="${alt}">\n</figure>`;
const paras = n => Array.from({ length: n }, (_, i) => `Paragraph ${i + 1} says something worth reading here.`);

// A card that sets nested quotes as single where the text has double still
// finds its sentence, so a card beside it is moved.
{
  const body = paras(10);
  body[5] = 'You cannot wake up one morning as a physician the way you can wake up as a “software engineer.”';
  body.splice(6, 0, card('You cannot wake up one morning as a physician the way you can wake up as a ‘software engineer.’'));
  const result = placeCards(['# T', ...body].join('\n\n'));
  assert.strictEqual(result.cardOnly.length, 0);
  assert.strictEqual(result.moves.length, 1);
  assert(result.moves[0].between >= 2);
}

// A line that is only on its card cannot echo anything: reported, not moved.
{
  const body = paras(6);
  body.splice(2, 0, card('It runs on USB-C. It sequences DNA in real time.'));
  const markdown = ['# T', ...body].join('\n\n');
  const result = placeCards(markdown);
  assert.deepStrictEqual(result.cardOnly.map(c => c.quote), ['It runs on USB-C. It sequences DNA in real time.']);
  assert.deepStrictEqual(result.unplaced, []);
  assert.strictEqual(result.text, markdown);
}

// Paragraphs split by single newlines: the draft is left alone with a reason.
{
  const long = n => `Sentence ${n} goes on for long enough to be a whole paragraph of prose, the way a real draft paragraph runs on and on for a while.`;
  const markdown = ['# T', [long(1), long(2), long(3), long(4)].join('\n'), card(long(2)), long(5)].join('\n\n');
  const result = placeCards(markdown);
  assert.match(result.refused, /single newlines \(from line 3, 3 in all\)/);
  assert.strictEqual(result.text, markdown);
}

// A card made from a > blockquote stays right after its quote.
{
  const body = paras(8);
  body.splice(4, 0, '> The river does not negotiate.', card('The river does not negotiate.'));
  const markdown = ['# T', ...body].join('\n\n');
  const result = placeCards(markdown);
  assert.strictEqual(result.moves.length, 0);
  assert.strictEqual(result.text, markdown);
}

// A card with no allowed place stays exactly where it was, even while another
// card in the draft moves. It used to land right after its own sentence.
{
  const alone = paras(5);
  alone.splice(1, 0, card('Paragraph 3 says something worth reading here.'));
  const markdown = ['# T', ...alone].join('\n\n');
  const result = placeCards(markdown);
  assert.strictEqual(result.unplaced.length, 1);
  assert.match(result.unplaced[0].reason, /left where it was/);
  assert.strictEqual(result.text, markdown);

  const p = paras(5);
  const stuck = card(p[2]);
  const mover = card(p[0]);
  const both = placeCards(['# T', p[0], mover, p[1], stuck, ...p.slice(2)].join('\n\n'));
  assert.deepStrictEqual(both.unplaced.map(u => u.quote), [p[2]]);
  assert.deepStrictEqual(both.moves.map(m => m.quote), [p[0]]);
  assert(both.text.includes([p[1], stuck, p[2]].join('\n\n')), 'the stuck card kept its place');
  assert(!both.text.includes([p[0], mover].join('\n\n')), 'the other card moved');
}

console.log('placePullquotes tests passed');
