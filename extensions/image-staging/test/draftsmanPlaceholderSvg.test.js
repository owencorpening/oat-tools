'use strict';

// Issue #6: the placeholder named Flag Image, the command that creates a
// placeholder, instead of the ones that resolve it.

const assert = require('assert');
const { buildSvg } = require('../scripts/generate-draftsman-placeholder');
const { contributes } = require('../package.json');

function draftsmanCommandName(id) {
  const { title } = contributes.commands.find(command => command.command === id);
  return title.split('— ')[1];
}

const svg = buildSvg();
for (const id of ['oatImages.sweepArticle', 'oatImages.reviewImage']) {
  assert(svg.includes(draftsmanCommandName(id)), `placeholder should name "${draftsmanCommandName(id)}"`);
}
assert(!svg.includes('Flag Image'), 'Flag Image creates placeholders; it does not resolve them');
assert(svg.includes('do not publish'));

console.log('draftsmanPlaceholderSvg tests passed');
