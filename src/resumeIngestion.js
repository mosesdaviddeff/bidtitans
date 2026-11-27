import { parseResumeProfile } from "./resumeProfileParser.js";

const MAX_RESUME_SIZE = 10 * 1024 * 1024;
const MAX_PDF_PAGES = 100;

async function extractPdfText(file) {
  const [pdfjs, { default: pdfWorker }] = await Promise.all([
    import("pdfjs-dist"),
    import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
  ]);
  pdfjs.GlobalWorkerOptions.workerSrc = pdfWorker;
  const loadingTask = pdfjs.getDocument({ data: await file.arrayBuffer() });
  const document = await loadingTask.promise;
  try {
    if (document.numPages > MAX_PDF_PAGES) {
      throw new Error(`PDF resumes must have ${MAX_PDF_PAGES} pages or fewer.`);
    }

    const pages = [];
    for (let pageNumber = 1; pageNumber <= document.numPages; pageNumber += 1) {
      const page = await document.getPage(pageNumber);
      const content = await page.getTextContent();
      const lines = [];
      let currentLine = "";
      let currentY = null;
      for (const item of content.items) {
        if (!("str" in item) || !item.str.trim()) continue;
        const y = item.transform?.[5];
        if (currentLine && y != null && currentY != null && Math.abs(y - currentY) > 2) {
          lines.push(currentLine.trim());
          currentLine = "";
        }
        currentLine += `${item.str} `;
        if (y != null) currentY = y;
      }
      if (currentLine.trim()) lines.push(currentLine.trim());
      pages.push(lines.join("\n"));
    }
    return pages.join("\n\n");
  } finally {
    await document.destroy();
  }
}

export async function extractResumeProfile(file) {
  if (!file) throw new Error("Choose a resume file first.");
  if (file.size > MAX_RESUME_SIZE) throw new Error("Resume files must be 10 MB or smaller.");

  const extension = file.name.split(".").pop()?.toLowerCase();
  let text;
  if (extension === "txt") {
    text = await file.text();
  } else if (extension === "docx") {
    const { default: mammoth } = await import("mammoth");
    const result = await mammoth.extractRawText({ arrayBuffer: await file.arrayBuffer() });
    text = result.value;
  } else if (extension === "pdf") {
    text = await extractPdfText(file);
  } else {
    throw new Error("Use a text-based PDF, DOCX, or TXT resume.");
  }

  return parseResumeProfile(text);
}
