'use strict';
const assert = require('assert');
const { parseCsv, stringifyCsv, readTable } = require('../lib/csv');

// Both ways: what is written reads back the same.
const hard = [
  ['Name', 'Größe, m', 'He said "hi"'],
  ['Line one\nline two', 'سد النهضة', '三峡大坝 🌊'],
  ['a\r\nb', '', ' spaces '],
  ['"', '""', ',']
];
assert.deepStrictEqual(parseCsv(stringifyCsv(hard)), hard);
for (const one of [[['only'], [''], ['x']], [['', '']], [['a', '']]]) {
  assert.deepStrictEqual(parseCsv(stringifyCsv(one)), one);
}
assert.strictEqual(stringifyCsv([['a', 'b,c'], ['d"e', 'f\ng']]), 'a,"b,c"\r\n"d""e","f\ng"\r\n');

// Files from elsewhere: a byte order mark, any line end, no last line end.
for (const text of ['\uFEFFa,b\n1,2', 'a,b\r\n1,2\r\n', 'a,b\r1,2\r', 'a,b\n\n1,2\n\n']) {
  assert.deepStrictEqual(parseCsv(text), [['a', 'b'], ['1', '2']]);
}
assert.deepStrictEqual(parseCsv('a,\n,b\nc,'), [['a', ''], ['', 'b'], ['c', '']]);
assert.deepStrictEqual(parseCsv('36" pipe,x'), [['36" pipe', 'x']]);
assert.deepStrictEqual(parseCsv(''), []);

// Broken files say where, instead of giving a table that looks right.
assert.throws(() => parseCsv('a,b\n"x,1\n2,3'), /quote opened on line 2 is never closed/);
assert.throws(() => parseCsv('a,b\n"x"y,1'), /text after a closing quote on line 2/);
assert.throws(() => readTable('a,b\n1,000,2'), /data row 1 has 3 fields and the header has 2/);
assert.throws(() => readTable('\n'), /empty/);
assert.deepStrictEqual(readTable('a,b,c\n1'), { headers: ['a', 'b', 'c'], rows: [['1', '', '']] });

console.log('csv tests passed');
