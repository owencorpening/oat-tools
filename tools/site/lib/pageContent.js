'use strict';

// What a reader would call a page's content, for telling a real change from a
// change to the site's furniture: the title, the description, and inside
// <main> the words, pictures and links. Left out, so that redesigning the site
// doesn't make every page look new: tags and attributes, HTML comments,
// scripts, the newsletter and comments boxes, Previous / Next links, links to
// an image's full-size copy, and everything outside <main>.
// Used for lastmod in sitemap.xml (lastmod.js) and for IndexNow (../indexnow.js).

function pageContent(html) {
  const pick = (re) => (re.exec(html) || ['', ''])[1];
  const title = pick(/<title>([\s\S]*?)<\/title>/i);
  const description = pick(/<meta name="description" content="([^"]*)"/i);
  const main = (/<main\b[\s\S]*<\/main>/i.exec(html) || [html])[0]
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, '')
    .replace(/<section class="(?:signup|comments)"[\s\S]*?<\/section>/gi, '')
    .replace(/<nav class="pager(?:-top)?"[\s\S]*?<\/nav>/gi, '');
  const pictures = [...main.matchAll(/<(?:img|source|video)\b[^>]*>/gi)]
    .map((m) => ['src', 'srcset', 'alt'].map((a) => (new RegExp(`\\s${a}="([^"]*)"`, 'i').exec(m[0]) || ['', ''])[1]).join('|'));
  const links = [...main.matchAll(/<a\b[^>]*\shref="([^"]*)"/gi)]
    .map((m) => m[1]).filter((h) => !/^(?:\.\.\/)*assets\//.test(h));
  const text = main.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  return JSON.stringify([title, description, text, pictures, links]);
}

module.exports = { pageContent };
