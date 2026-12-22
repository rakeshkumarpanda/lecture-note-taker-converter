// Prints the notes page to PDF with Chromium, after every formula and diagram is drawn.
const { BrowserWindow } = require('electron');
const fs = require('fs');

// Number of pages in a PDF made by Chromium.
function countPages(pdf) {
  return (pdf.toString('latin1').match(/\/Type\s*\/Page(?![a-zA-Z])/g) || []).length;
}

// With maxPages, the page is printed a little smaller each time until it fits.
const SCALES = [1, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6, 0.55, 0.5];

async function htmlToPdf(htmlPath, pdfPath, { timeoutMs = 45000, maxPages = 0 } = {}) {
  const win = new BrowserWindow({
    show: false,
    width: 1000,
    height: 1400,
    webPreferences: { offscreen: false, javascript: true, contextIsolation: true, sandbox: true },
  });
  try {
    await win.loadFile(htmlPath, { search: 'print=1' });
    const start = Date.now();
    // Wait for KaTeX and Mermaid to finish.
    while (Date.now() - start < timeoutMs) {
      const ready = await win.webContents.executeJavaScript('window.__notesReady === true', true).catch(() => false);
      if (ready) break;
      await new Promise((r) => setTimeout(r, 250));
    }
    const print = (scale) => win.webContents.printToPDF({
      scale,
      printBackground: true,
      pageSize: 'A4',
      margins: { top: 0.6, bottom: 0.7, left: 0.6, right: 0.6 },
      displayHeaderFooter: true,
      headerTemplate: '<span></span>',
      footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#888;">' +
        '<span class="pageNumber"></span> / <span class="totalPages"></span></div>',
      generateDocumentOutline: true,
    });
    let pdf = await print(1);
    for (let i = 1; maxPages && countPages(pdf) > maxPages; i++) {
      if (i === SCALES.length) throw new Error(`It does not fit on ${maxPages} pages.`);
      pdf = await print(SCALES[i]);
    }
    fs.writeFileSync(pdfPath, pdf);
    return pdfPath;
  } finally {
    win.destroy();
  }
}

module.exports = { htmlToPdf, countPages };
