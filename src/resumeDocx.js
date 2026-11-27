import {
  AlignmentType,
  BorderStyle,
  Document,
  HeadingLevel,
  Packer,
  Paragraph,
  TextRun,
} from "docx";
import { buildTailoredResumeData } from "./resumeData.js";

const NORMAL_FONT = "Calibri";
const NORMAL_SIZE = 22;

const textRun = (text, options = {}) => new TextRun({
  text: String(text || ""),
  font: NORMAL_FONT,
  size: NORMAL_SIZE,
  ...options,
});

const paragraph = (children, options = {}) => new Paragraph({
  spacing: { after: 200, line: 276, lineRule: "auto" },
  children,
  ...options,
});

function sectionHeading(title) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_1,
    keepNext: true,
    keepLines: true,
    spacing: { before: 480, after: 0 },
    children: [textRun(title, { bold: true, size: 28, color: "365F91" })],
  });
}

export function createResumeDocument(data) {
  const children = [
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 300, line: 240, lineRule: "auto" },
      border: {
        bottom: { style: BorderStyle.SINGLE, size: 8, color: "4F81BD", space: 4 },
      },
      children: [textRun(data.fullName, { size: 52, color: "17365D" })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 80, line: 240, lineRule: "auto" },
      children: [textRun(data.headline, { bold: true })],
    }),
  ];

  const contact = [data.email, data.phone, data.location, data.linkedin, data.portfolio]
    .filter(Boolean)
    .join(" | ");
  if (contact) {
    children.push(paragraph([textRun(contact)], {
      alignment: AlignmentType.CENTER,
      spacing: { after: 0, line: 240, lineRule: "auto" },
    }));
  }
  children.push(new Paragraph({}));

  if (data.summary.trim()) {
    children.push(sectionHeading("Professional Summary"));
    children.push(paragraph([textRun(data.summary)], { keepLines: true }));
  }

  if (data.skillGroups.length) {
    children.push(sectionHeading("Skills"));
    data.skillGroups.forEach((group) => {
      children.push(paragraph([
        textRun(`${group.label} `, { bold: true }),
        textRun(group.skills.join(", ")),
      ], { keepLines: true }));
    });
  }

  if (data.experience.length) {
    children.push(sectionHeading("Professional Experience"));
    data.experience.forEach((experience) => {
      children.push(paragraph([
        textRun(experience.title || "Software Engineer", { bold: true, size: 24 }),
      ], { spacing: { after: 0, line: 240, lineRule: "auto" }, keepNext: true }));

      const companyLine = [textRun(experience.company, { bold: true, size: 24 })];
      if (experience.location) companyLine.push(textRun(` | ${experience.location}`));
      children.push(paragraph(companyLine, {
        spacing: { after: 0, line: 240, lineRule: "auto" },
        keepNext: true,
      }));

      if (experience.dates) {
        children.push(paragraph([textRun(experience.dates)], {
          spacing: { after: 80, line: 240, lineRule: "auto" },
          keepNext: experience.bullets.length > 0,
        }));
      }

      experience.bullets.forEach((bullet) => {
        children.push(new Paragraph({
          bullet: { level: 0 },
          indent: { left: 720, hanging: 360 },
          spacing: { after: 100, line: 276, lineRule: "auto" },
          keepLines: true,
          children: [textRun(bullet)],
        }));
      });
    });
  }

  if (data.education.length) {
    children.push(sectionHeading("Education"));
    data.education.forEach((education) => {
      children.push(paragraph([textRun(education.degree, { bold: true })], {
        spacing: { after: 0, line: 240, lineRule: "auto" },
        keepNext: true,
      }));
      if (education.institution) {
        children.push(paragraph([textRun(education.institution, { bold: true })], {
          spacing: { after: 0, line: 240, lineRule: "auto" },
          keepNext: Boolean(education.dateRange),
        }));
      }
      if (education.dateRange) {
        children.push(paragraph([textRun(education.dateRange, { bold: true })], {
          spacing: { after: 160, line: 240, lineRule: "auto" },
        }));
      }
    });
  }

  return new Document({
    creator: "BidTitans",
    title: `Resume - ${data.fullName}`,
    styles: {
      default: {
        document: {
          run: { font: NORMAL_FONT, size: NORMAL_SIZE, color: "000000" },
          paragraph: { spacing: { after: 200, line: 276, lineRule: "auto" } },
        },
      },
    },
    sections: [{
      properties: {
        page: {
          size: { width: 12240, height: 15840 },
          margin: { top: 720, right: 720, bottom: 720, left: 720 },
        },
      },
      children,
    }],
  });
}

export function resumeDocxFilename(profileName) {
  const safeName = profileName.trim().replace(/[<>:"/\\|?*\x00-\x1F]/g, "").replace(/\s+/g, " ");
  return `${safeName || "Candidate"}.docx`;
}

export async function generateDocxResume(bidder, job) {
  const data = buildTailoredResumeData(bidder, job);
  const blob = await Packer.toBlob(createResumeDocument(data));
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = resumeDocxFilename(data.fullName);
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
