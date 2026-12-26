'use strict';

// How a pull quote card looks and how it is embedded. Shared by the Promote
// Pullquote commands (extension.js) and tools/pullquotes/add-pullquotes.js, so
// there is one design. Spec: oat-standards/sops/actions/sop-blockquote-image.md

// Markdown's \* is a star and \$ a dollar sign. A backslash before anything
// else, as in C:\new, is a backslash.
function escapeHtml(s) {
  return String(s)
    .replace(/\\([!-/:-@[-`{-~])/g, '$1')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function generateQuoteDescriptor(text) {
  const words = text
    .replace(/[^a-zA-Z0-9 ]/g, '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 6);
  if (words.length === 0) return 'quote';
  return words
    .map((w, i) => i === 0
      ? w.toLowerCase()
      : w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()
    )
    .join('');
}

// Shown bottom right on every pull quote image: Owen's own site (was the Substack address).
const PULLQUOTE_WATERMARK = 'owensappliedthinking.com';

function renderPullquoteHtml(text) {
  return `<!DOCTYPE html>
<html><head><meta charset="UTF-8">
<style>
  body{margin:0;background:transparent;font-family:Arial,'Helvetica Neue',sans-serif;}
  .pullquote-frame{
    display:inline-block;
    box-sizing:border-box;
    background:#d2e8ee;
    border-left:8px solid #005f73;
    padding:10px 44px 8px 52px;
    position:relative;
    max-width:640px;
  }
  .quote-text{
    font-size:24px;
    font-style:italic;
    color:#003366;
    line-height:1.3;
    margin:0;
    text-align:center;
    overflow-wrap:anywhere; /* a word longer than the card breaks; it isn't cut off */
  }
  .quote-text::before{
    content:'\\201C';
    font-size:48px;
    font-weight:bold;
    color:#005f73;
    font-family:Georgia,'Times New Roman',serif;
    line-height:0;
    vertical-align:-0.32em;
    margin-right:4px;
  }
  .quote-text::after{
    content:'\\201D';
    font-size:20px;
    font-weight:bold;
    color:#005f73;
    font-family:Georgia,'Times New Roman',serif;
    margin-left:2px;
  }
  .watermark{
    margin-top:4px;
    text-align:right;
    font-size:11px;
    color:#5a7a8f;
  }
</style></head>
<body>
<div class="pullquote-frame">
  <p class="quote-text">${escapeHtml(text)}</p>
  <div class="watermark">${PULLQUOTE_WATERMARK}</div>
</div>
</body></html>`;
}

// The dark navy card: the look of the retired Python renderer
// (tools/blockquotes/blockquote-renderer.py, removed in 5b3be55), rebuilt in
// HTML at the same 900px width and the same measurements. Older posts use it;
// the light card above is the current standard.
function renderNavyPullquoteHtml(text) {
  return `<!DOCTYPE html>
<html><head><meta charset="UTF-8">
<style>
  body{margin:0;background:transparent;font-family:'Liberation Sans',Arial,'Helvetica Neue',sans-serif;}
  .pullquote-frame{
    box-sizing:border-box;
    width:900px;
    background:#003366;
    border-left:19px solid #94d2bd;
    padding:85px 60px 46px 41px;
    position:relative;
  }
  .quote-mark{
    position:absolute;
    left:31px;
    top:15px;
    font-size:96px;
    font-style:italic;
    line-height:1.149;
    color:#94d2bd;
  }
  .quote-text{
    font-size:30px;
    font-style:italic;
    color:#fff;
    line-height:40px;
    margin:0;
    overflow-wrap:anywhere;
    position:relative;
  }
  .watermark{
    position:absolute;
    right:14px;
    bottom:10px;
    font-size:12px;
    line-height:14px;
    color:#fff;
  }
</style></head>
<body>
<div class="pullquote-frame">
  <div class="quote-mark">\u201D</div>
  <p class="quote-text">${escapeHtml(text)}</p>
  <div class="watermark">${PULLQUOTE_WATERMARK}</div>
</div>
</body></html>`;
}

const PULLQUOTE_VARIANTS = { light: renderPullquoteHtml, navy: renderNavyPullquoteHtml };

// The embed every published pull quote uses.
function pullquoteEmbed(pngUrl, text) {
  return `<figure>\n  <img class="oat-pullquote" src="${pngUrl}" width="600" alt="${escapeHtml(text)}">\n</figure>`;
}

module.exports = {
  escapeHtml,
  generateQuoteDescriptor,
  renderPullquoteHtml,
  renderNavyPullquoteHtml,
  pullquoteEmbed,
  PULLQUOTE_VARIANTS,
  PULLQUOTE_WATERMARK
};
