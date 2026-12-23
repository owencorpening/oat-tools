'use strict';

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const Module = require('module');

const originalLoad = Module._load;
Module._load = function load(request, parent, isMain) {
  if (request === 'vscode') return {};
  return originalLoad.call(this, request, parent, isMain);
};

const {
  reviewImage,
  findImageLineAtCursor,
  pickEngineChoice
} = require('../lib/draftsmanReviewCommand');
const engine2 = require('../lib/draftsmanEngine2');

Module._load = originalLoad;

const PLACEHOLDER_LINE = '![TODO:IMG "wetland context"](.draftsman/placeholder-image-needed.png)';
const STOCK_RESOLVED_LINE = '![Wetland Restoration](https://raw.githubusercontent.com/owencorpening/oat-assets/main/water-series/part-09/wetland/wetland.jpg)';
const GENERATED_RESOLVED_LINE = '![Generated Cyanotype Illustration](https://raw.githubusercontent.com/owencorpening/oat-assets/main/water-series/part-09/illustration/illustration.png)';

function fakeEditor(lineText) {
  return {
    document: {
      languageId: 'markdown',
      lineCount: 1,
      lineAt: () => ({ text: lineText, range: { end: { line: 0, character: lineText.length } } })
    },
    selection: { active: { line: 0 } },
    edit: async () => true
  };
}

function fakeVscode(editor, { engineChoiceValue = 'stock', messages = [] } = {}) {
  return {
    window: {
      activeTextEditor: editor,
      showErrorMessage: () => {},
      showInformationMessage: message => { messages.push(message); },
      showQuickPick: async items => items.find(item => item.value === engineChoiceValue) || null
    }
  };
}

function testFindImageLineAtCursorDetectsPlaceholder() {
  const doc = { lineAt: () => ({ text: PLACEHOLDER_LINE }) };
  const result = findImageLineAtCursor(doc, 0);
  assert.strictEqual(result.isPlaceholder, true);
  assert.strictEqual(result.alt, 'TODO:IMG "wetland context"');
}

function testFindImageLineAtCursorDetectsResolvedImage() {
  const doc = { lineAt: () => ({ text: STOCK_RESOLVED_LINE }) };
  const result = findImageLineAtCursor(doc, 0);
  assert.strictEqual(result.isPlaceholder, false);
  assert.strictEqual(result.currentSrc, 'https://raw.githubusercontent.com/owencorpening/oat-assets/main/water-series/part-09/wetland/wetland.jpg');
}

function testFindImageLineAtCursorReturnsNullForNonImageLine() {
  const doc = { lineAt: () => ({ text: 'Just a plain sentence, no image here.' }) };
  assert.strictEqual(findImageLineAtCursor(doc, 0), null);
}

async function testReviewImageOnPlaceholderViaStockDoesNotRemoveAnything() {
  const editor = fakeEditor(PLACEHOLDER_LINE);
  const messages = [];
  const vscode = fakeVscode(editor, { engineChoiceValue: 'stock', messages });

  const result = await reviewImage({
    vscode,
    ledgerWriter: {},
    stageEngine1Result: async () => ({ asset: { id: 'asset-1' } }),
    runManualSearch: async () => ({ provider: 'pexels', sourceUrl: 'https://pexels.com/x' }),
    place: async options => ({ placed: options }),
    buildPlacement: ({ asset }) => ({ placement: { id: 'p', assetId: asset.id }, saga: { id: 's' } }),
    resolveLine: () => async () => {},
    repoPath: '/repo/oat-assets'
  });

  assert.strictEqual(result.placed.asset.id, 'asset-1');
  assert.strictEqual(result.previousAsset, null, 'a placeholder has no old asset to report');
  assert(messages.includes('OAT: Draftsman placed the image.'));
}

// Bug #2: Review must never delete the replaced image's asset folder. Runs
// against a REAL temp images repo with the real (default) old-asset
// locator, and asserts the folder and file survive and the path is reported.
async function testReviewImageOnStockResolvedViaGenerateLeavesOldAssetInPlace() {
  const { repoPath, assetDir, imagePath } = makeTempImagesRepo('water-series/part-09/wetland', 'wetland.jpg');
  try {
    const editor = fakeEditor(STOCK_RESOLVED_LINE);
    const messages = [];
    const vscode = fakeVscode(editor, { engineChoiceValue: 'generate', messages });

    const result = await reviewImage({
      vscode,
      ledgerWriter: { saveAsset: async ({ asset }) => ({ asset: { ...asset, id: 'asset-2' } }) },
      buildGeneratePrompt: () => 'a prompt',
      waitForGeneratedImage: async () => true,
      awaitGeneratedIntake: async () => ({ id: 'pre-save-id', title: 'Generated' }),
      place: async options => ({ placed: options }),
      buildPlacement: ({ asset }) => ({ placement: { id: 'p', assetId: asset.id }, saga: { id: 's' } }),
      resolveLine: () => async () => {},
      repoPath
    });

    assert(fs.existsSync(assetDir), 'old asset folder must not be deleted');
    assert(fs.existsSync(imagePath), 'old image file must not be deleted');
    assert.deepStrictEqual(result.previousAsset, {
      src: 'https://raw.githubusercontent.com/owencorpening/oat-assets/main/water-series/part-09/wetland/wetland.jpg',
      assetDir
    });
    assert(messages.some(message => message.includes(assetDir)), 'notification should report the old asset path');
  } finally {
    fs.rmSync(repoPath, { recursive: true, force: true });
  }
}

async function testReviewImageOnGeneratedResolvedViaStockLeavesOldAssetInPlace() {
  const { repoPath, assetDir, imagePath } = makeTempImagesRepo('water-series/part-09/illustration', 'illustration.png');
  try {
    const editor = fakeEditor(GENERATED_RESOLVED_LINE);
    const vscode = fakeVscode(editor, { engineChoiceValue: 'stock' });

    const result = await reviewImage({
      vscode,
      ledgerWriter: {},
      stageEngine1Result: async () => ({ asset: { id: 'asset-3' } }),
      runManualSearch: async () => ({ provider: 'pexels', sourceUrl: 'https://pexels.com/y' }),
      place: async options => ({ placed: options }),
      buildPlacement: ({ asset }) => ({ placement: { id: 'p', assetId: asset.id }, saga: { id: 's' } }),
      resolveLine: () => async () => {},
      repoPath
    });

    assert(fs.existsSync(imagePath), 'old generated image must not be deleted');
    assert.strictEqual(result.previousAsset.assetDir, assetDir);
  } finally {
    fs.rmSync(repoPath, { recursive: true, force: true });
  }
}

// A non-Draftsman image (not a raw GitHub URL) is reported by its src.
async function testReviewImageOnForeignImageReportsSrcWithoutDeleting() {
  const editor = fakeEditor('![Chart](images/local-chart.png)');
  const messages = [];
  const vscode = fakeVscode(editor, { engineChoiceValue: 'stock', messages });

  const result = await reviewImage({
    vscode,
    ledgerWriter: {},
    stageEngine1Result: async () => ({ asset: { id: 'asset-4' } }),
    runManualSearch: async () => ({ provider: 'pexels', sourceUrl: 'https://pexels.com/z' }),
    place: async options => ({ placed: options }),
    buildPlacement: ({ asset }) => ({ placement: { id: 'p', assetId: asset.id }, saga: { id: 's' } }),
    resolveLine: () => async () => {},
    repoPath: '/repo/oat-assets'
  });

  assert.deepStrictEqual(result.previousAsset, { src: 'images/local-chart.png', assetDir: null });
  assert(messages.some(message => message.includes('images/local-chart.png') && message.includes('not removed')));
}

function makeTempImagesRepo(relAssetDir, fileName) {
  const repoPath = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-assets-'));
  const assetDir = path.join(repoPath, relAssetDir);
  fs.mkdirSync(assetDir, { recursive: true });
  const imagePath = path.join(assetDir, fileName);
  fs.writeFileSync(imagePath, 'fake image bytes');
  return { repoPath, assetDir, imagePath };
}

async function testReviewImageErrorsWhenCursorNotOnImageLine() {
  const editor = fakeEditor('Not an image line at all.');
  const vscode = fakeVscode(editor);
  let errorShown = false;
  vscode.window.showErrorMessage = () => { errorShown = true; };

  const result = await reviewImage({ vscode, ledgerWriter: {} });

  assert.strictEqual(result, null);
  assert.strictEqual(errorShown, true);
}

async function testReviewImageReturnsNullWhenEngineChoiceCancelled() {
  const editor = fakeEditor(PLACEHOLDER_LINE);
  const vscode = fakeVscode(editor, { engineChoiceValue: 'nonexistent' }); // showQuickPick returns null
  const result = await reviewImage({ vscode, ledgerWriter: {} });
  assert.strictEqual(result, null);
}

async function testReviewImageGenerateReturnsNullWhenNothingIntakeYet() {
  const editor = fakeEditor(PLACEHOLDER_LINE);
  const vscode = fakeVscode(editor, { engineChoiceValue: 'generate' });
  let placeCalled = false;

  const result = await reviewImage({
    vscode,
    ledgerWriter: {},
    buildGeneratePrompt: () => 'a prompt',
    waitForGeneratedImage: async () => true,
    awaitGeneratedIntake: async () => null, // nothing generated yet
    place: async () => { placeCalled = true; }
  });

  assert.strictEqual(result, null);
  assert.strictEqual(placeCalled, false, 'must not place anything when Engine 2 has nothing to intake yet');
}

// Issue #5: Review > Generate opened the Downloads picker as soon as the
// prompt was copied. Runs the real Engine 2 against a temp Downloads folder.
// `duringWait` is what the author does before saying the image is ready.
async function runGenerateReview({ lines, duringWait = () => {}, ready = true }) {
  const downloadsDir = fs.mkdtempSync(path.join(os.tmpdir(), 'oat-review-downloads-'));
  const events = [];
  const editor = multiLineEditor(lines);
  const vscode = fakeVscode(editor);
  vscode.env = { clipboard: { writeText: async () => { events.push('prompt copied'); } } };
  vscode.window.showErrorMessage = message => { events.push(`error: ${message}`); };
  vscode.window.showTextDocument = async document => {
    assert.strictEqual(document, editor.document);
    events.push('article shown again');
    return editor;
  };
  vscode.window.showQuickPick = async (items, options = {}) => {
    const generate = items.find(item => item.value === 'generate');
    if (generate) return generate;
    const readyItem = items.find(item => item.value === 'ready');
    if (readyItem) {
      events.push('waiting');
      assert.strictEqual(options.ignoreFocusOut, true, 'the wait must survive switching to the browser');
      fs.writeFileSync(path.join(downloadsDir, 'new-image.png'), 'image bytes');
      duringWait({ lines, vscode });
      return ready ? readyItem : undefined;
    }
    events.push(`picker: ${items.map(item => item.detail).join(', ')}`);
    return items[0];
  };

  try {
    const result = await reviewImage({
      vscode,
      ledgerWriter: {},
      awaitGeneratedIntake: options => engine2.awaitGeneratedIntake({ ...options, downloadsDir }),
      buildPlacement: ({ asset }) => ({ placement: { id: 'p', assetId: asset.id }, saga: { id: 's' } }),
      place: async ({ writeSnippet }) => { events.push('placed'); await writeSnippet({ snippet: 'NEW IMAGE' }); return {}; },
      repoPath: '/repo/oat-assets'
    });
    return { result, events, lines };
  } finally {
    fs.rmSync(downloadsDir, { recursive: true, force: true });
  }
}

function multiLineEditor(lines) {
  const document = {
    languageId: 'markdown',
    get lineCount() { return lines.length; },
    lineAt: n => ({ text: lines[n], range: n })
  };
  return {
    document,
    selection: { active: { line: lines.indexOf(PLACEHOLDER_LINE) } },
    edit: async build => { build({ replace: (n, text) => { lines[n] = text; } }); return true; }
  };
}

async function testGenerateWaitsForGoAheadBeforeOpeningPicker() {
  const { events, lines } = await runGenerateReview({ lines: ['Intro.', PLACEHOLDER_LINE] });
  assert.deepStrictEqual(events, ['prompt copied', 'waiting', 'picker: new-image.png', 'placed'],
    'the picker opens only after the go-ahead, and lists the image saved during the wait');
  assert.deepStrictEqual(lines, ['Intro.', 'NEW IMAGE']);
}

async function testGenerateCancelledWaitChangesNothing() {
  const { result, events, lines } = await runGenerateReview({ lines: ['Intro.', PLACEHOLDER_LINE], ready: false });
  assert.strictEqual(result, null);
  assert.deepStrictEqual(events, ['prompt copied', 'waiting']);
  assert.deepStrictEqual(lines, ['Intro.', PLACEHOLDER_LINE]);
}

async function testGenerateFollowsLineMovedDuringWait() {
  const { lines } = await runGenerateReview({
    lines: ['Intro.', PLACEHOLDER_LINE],
    duringWait: ({ lines: current, vscode }) => {
      current.unshift('Added while generating.');
      vscode.window.activeTextEditor = {}; // looking at another file
    }
  });
  assert.deepStrictEqual(lines, ['Added while generating.', 'Intro.', 'NEW IMAGE']);
}

async function testGenerateStopsWhenLineIsGoneOrAmbiguous() {
  for (const after of [['Intro.', 'Rewritten.'], ['Rewritten.', 'Intro.', PLACEHOLDER_LINE, PLACEHOLDER_LINE]]) {
    const { result, events, lines } = await runGenerateReview({
      lines: ['Intro.', PLACEHOLDER_LINE],
      duringWait: ({ lines: current }) => { current.splice(0, current.length, ...after); }
    });
    assert.strictEqual(result, null);
    assert(!events.includes('placed'));
    assert(events.some(event => event.startsWith('error: ')), 'the author is told why');
    assert.deepStrictEqual(lines, after);
  }
}

(async () => {
  testFindImageLineAtCursorDetectsPlaceholder();
  testFindImageLineAtCursorDetectsResolvedImage();
  testFindImageLineAtCursorReturnsNullForNonImageLine();
  await testReviewImageOnPlaceholderViaStockDoesNotRemoveAnything();
  await testReviewImageOnStockResolvedViaGenerateLeavesOldAssetInPlace();
  await testReviewImageOnGeneratedResolvedViaStockLeavesOldAssetInPlace();
  await testReviewImageOnForeignImageReportsSrcWithoutDeleting();
  await testReviewImageErrorsWhenCursorNotOnImageLine();
  await testReviewImageReturnsNullWhenEngineChoiceCancelled();
  await testReviewImageGenerateReturnsNullWhenNothingIntakeYet();
  await testGenerateWaitsForGoAheadBeforeOpeningPicker();
  await testGenerateCancelledWaitChangesNothing();
  await testGenerateFollowsLineMovedDuringWait();
  await testGenerateStopsWhenLineIsGoneOrAmbiguous();
  console.log('draftsmanReviewCommand tests passed');
})().catch(error => {
  console.error(error);
  process.exit(1);
});
