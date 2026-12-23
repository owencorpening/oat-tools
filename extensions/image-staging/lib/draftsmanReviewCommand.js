'use strict';

const { parseImageLine } = require('./draftsmanMarker');
const engine1 = require('./draftsmanEngine1');
const engine2 = require('./draftsmanEngine2');
const { buildDraftsmanPlacement, resolvePlaceholderLine, runPlacement } = require('./draftsmanPlacement');
const { resolvePlacedAssetDirFromRawAssetUrl } = require('./imageAssetsRepo');
const { imagesRepoPath } = require('./plannedPlacementRunCommand');

function registerDraftsmanReviewCommand(context, vscode, options = {}) {
  context.subscriptions.push(
    vscode.commands.registerCommand('oatImages.reviewImage', () => reviewImage({ vscode, ...options }))
  );
}

function findImageLineAtCursor(document, cursorLine) {
  const lineText = document.lineAt(cursorLine).text;
  const parsed = parseImageLine(lineText);
  if (!parsed) return null;
  return { line: cursorLine, isPlaceholder: parsed.isPlaceholder, currentSrc: parsed.src, alt: parsed.alt };
}

// Where the line is now: its old position if it still reads the same there,
// else the only other line with the same text. -1 if it's gone or ambiguous.
function findLineAgain(document, oldLine, text) {
  if (oldLine < document.lineCount && document.lineAt(oldLine).text === text) return oldLine;
  const matches = [];
  for (let line = 0; line < document.lineCount; line++) {
    if (document.lineAt(line).text === text) matches.push(line);
  }
  return matches.length === 1 ? matches[0] : -1;
}

async function pickEngineChoice(vscode) {
  const picked = await vscode.window.showQuickPick(
    [
      { label: 'Search stock photos', description: 'Manual browsing, pre-filled query', value: 'stock' },
      { label: 'Generate new image', description: 'Single-image prompt-craft session', value: 'generate' }
    ],
    { placeHolder: 'Draftsman: how do you want to resolve this image?' }
  );
  return picked ? picked.value : null;
}

// Deliberately not the full webview (ImagePanelProvider is a singleton
// view provider, not reusable headlessly outside its own message loop) —
// a lighter QuickPick-based picker. No thumbnails is the accepted
// tradeoff of not reusing the webview for this pass.
async function runManualStockSearch({ vscode, ledgerWriter, prefilledQuery = '' } = {}) {
  const query = await vscode.window.showInputBox({ prompt: 'Search stock photos', value: prefilledQuery });
  if (!query) return null;

  const response = await ledgerWriter.searchImageProviders({ query });
  const results = (response && response.results) || [];
  if (results.length === 0) {
    vscode.window.showInformationMessage('OAT: No stock results found for that query.');
    return null;
  }

  const picked = await vscode.window.showQuickPick(
    results.map(result => ({
      label: result.title || result.provider,
      description: [result.provider, result.license].filter(Boolean).join(' · '),
      detail: result.sourceUrl,
      result
    })),
    { placeHolder: 'Select an image to insert' }
  );
  return picked ? picked.result : null;
}

// Must literally reuse Engine 1/Engine 2 from Sweep — no fourth mechanism.
async function reviewImage({
  vscode,
  ledgerWriter,
  stageEngine1Result = engine1.stageResult,
  buildGeneratePrompt = engine2.buildGeneratePrompt,
  waitForGeneratedImage = engine2.waitForGeneratedImage,
  awaitGeneratedIntake = engine2.awaitGeneratedIntake,
  place = runPlacement,
  buildPlacement = buildDraftsmanPlacement,
  resolveLine = resolvePlaceholderLine,
  runManualSearch = runManualStockSearch,
  pickEngine = pickEngineChoice,
  locateOldAsset = resolvePlacedAssetDirFromRawAssetUrl,
  repoPath
} = {}) {
  let editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showErrorMessage('OAT: No active editor.');
    return null;
  }
  if (editor.document.languageId !== 'markdown') {
    vscode.window.showErrorMessage('OAT: Active file must be a markdown document.');
    return null;
  }

  const cursorLine = editor.selection.active.line;
  const imageLine = findImageLineAtCursor(editor.document, cursorLine);
  const originalLineText = editor.document.lineAt(cursorLine).text;
  if (!imageLine) {
    vscode.window.showErrorMessage('OAT: Cursor must be on a Draftsman image line (placeholder or resolved).');
    return null;
  }

  const engineChoice = await pickEngine(vscode);
  if (!engineChoice) return null;

  let asset = null;
  if (engineChoice === 'stock') {
    const result = await runManualSearch({ vscode, ledgerWriter, prefilledQuery: imageLine.alt || '' });
    if (!result) return null;
    const staged = await stageEngine1Result({ ledgerWriter, result });
    asset = staged && staged.asset;
  } else {
    const prompt = buildGeneratePrompt({ context: imageLine.alt });
    if (!(await waitForGeneratedImage({ vscode, prompt }))) return null;
    const generatedAsset = await awaitGeneratedIntake({ vscode, context: imageLine.alt });
    if (!generatedAsset) return null; // nothing picked — author can re-run Review

    // The author may have edited the article, or moved to another file, while
    // generating. Go back to the article and find the line again.
    if (vscode.window.activeTextEditor !== editor) {
      editor = await vscode.window.showTextDocument(editor.document);
    }
    imageLine.line = findLineAgain(editor.document, imageLine.line, originalLineText);
    if (imageLine.line === -1) {
      vscode.window.showErrorMessage(
        'OAT: The image line changed while you were generating, so nothing was placed. Your image is still in Downloads: put the cursor on the line and run Review again.'
      );
      return null;
    }

    if (ledgerWriter && ledgerWriter.saveAsset) {
      const saved = await ledgerWriter.saveAsset({ asset: generatedAsset });
      asset = (saved && saved.asset) || generatedAsset;
    } else {
      asset = generatedAsset;
    }
  }

  if (!asset) return null;

  const resolvedRepoPath = repoPath || imagesRepoPath(vscode);
  const { placement, saga } = buildPlacement({ vscode, editor, asset });
  const placed = await place({
    db: {},
    sagaId: saga.id,
    repoPath: resolvedRepoPath,
    ledger: ledgerWriter,
    asset,
    placement,
    writeSnippet: resolveLine({ vscode, editor, lineNumber: imageLine.line })
  });

  // Never delete the replaced image's asset automatically: Review accepts
  // any markdown image line, and the same asset can be used by other
  // articles. Report where the old asset lives so cleanup is deliberate.
  let previousAsset = null;
  if (!imageLine.isPlaceholder && imageLine.currentSrc) {
    const located = locateOldAsset({ repoPath: resolvedRepoPath, rawAssetUrl: imageLine.currentSrc });
    previousAsset = {
      src: imageLine.currentSrc,
      assetDir: located && located.status === 'resolved' ? located.assetDir : null
    };
  }

  vscode.window.showInformationMessage(replacementMessage(previousAsset));
  return { ...placed, previousAsset };
}

function replacementMessage(previousAsset) {
  if (!previousAsset) return 'OAT: Draftsman placed the image.';
  if (previousAsset.assetDir) {
    return `OAT: Draftsman replaced the image. The old asset was left in place: ${previousAsset.assetDir}`;
  }
  return `OAT: Draftsman replaced the image. The old image (${previousAsset.src}) was not removed.`;
}

module.exports = {
  registerDraftsmanReviewCommand,
  reviewImage,
  findImageLineAtCursor,
  pickEngineChoice,
  runManualStockSearch
};
