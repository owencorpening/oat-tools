'use strict';

// The site's IndexNow key. It is public on purpose, not a secret: the build
// serves it at /<key>.txt, which is how search engines check that a ping
// (../indexnow.js) comes from the site's owner. To change it, put a new one
// here (8 to 128 letters, digits or hyphens) and publish.
module.exports = { INDEXNOW_KEY: '7a27e11fe4a5903349e50215182d8d20' }; // public by design, so: gitleaks:allow
