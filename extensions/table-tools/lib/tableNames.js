'use strict';

// Names and captions taken from a table's own headers. Shared by Promote All
// Tables and the CSV commands, so both name the same table the same way.

function generateDescriptor(headers) {
  const raw = headers[0].replace(/[^a-zA-Z0-9 ]/g, '').trim();
  const words = raw.split(/\s+/).filter(Boolean);
  if (words.length === 0) return 'table';
  return words
    .map((w, i) => i === 0
      ? w.toLowerCase()
      : w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()
    )
    .join('');
}

// Brief, structurally-derived caption — never fabricates an interpretation of
// the data, just names the columns, so it's always safe to auto-insert.
function inferTableCaption(headers) {
  if (headers.length <= 1) return headers[0] || 'Data table';
  return `${headers[0]} vs. ${headers[headers.length - 1]}`;
}

module.exports = { generateDescriptor, inferTableCaption };
