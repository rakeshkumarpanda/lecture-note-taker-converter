// Prints the notes page to PDF with Chromium, after every formula and diagram is drawn.
const { BrowserWindow } = require('electron');
const fs = require('fs');

async function htmlToPdf(htmlPath, pdfPath, { timeoutMs = 45000 } = {}) {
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
    const pdf = await win.webContents.printToPDF({
      printBackground: true,
      pageSize: 'A4',
      margins: { top: 0.6, bottom: 0.7, left: 0.6, right: 0.6 },
      displayHeaderFooter: true,
      headerTemplate: '<span></span>',
      footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#888;">' +
        '<span class="pageNumber"></span> / <span class="totalPages"></span></div>',
      generateDocumentOutline: true,
    });
    fs.writeFileSync(pdfPath, pdf);
    return pdfPath;
  } finally {
    win.destroy();
  }
}

module.exports = { htmlToPdf };
