const SECTION_FIELD = new Map([
  ["summary", "summary"],
  ["professional summary", "summary"],
  ["career summary", "summary"],
  ["profile", "summary"],
  ["professional profile", "summary"],
  ["about me", "summary"],
  ["career highlights", "summary"],
  ["summary of qualifications", "summary"],
  ["skills", "skills"],
  ["technical skills", "skills"],
  ["core competencies", "skills"],
  ["competencies", "skills"],
  ["technical expertise", "skills"],
  ["areas of expertise", "skills"],
  ["key skills", "skills"],
  ["experience", "experience"],
  ["work experience", "experience"],
  ["professional experience", "experience"],
  ["employment history", "experience"],
  ["work history", "experience"],
  ["career history", "experience"],
  ["education", "education"],
  ["education and training", "education"],
  ["education and skills", "education"],
  ["academic background", "education"],
  ["languages", "languages"],
]);

const SECTION_HEADINGS = new Set([
  ...SECTION_FIELD.keys(),
  "certifications",
  "licenses",
  "projects",
  "awards",
  "references",
  "publications",
  "volunteer experience",
  "volunteering",
  "interests",
  "professional affiliations",
  "work authorization",
  "additional information",
  "contact",
  "personal details",
]);

const ROLE_TITLE_PATTERN = /\b(?:engineer|developer|designer|manager|analyst|architect|consultant|accountant|nurse|scientist|researcher|teacher|specialist|director|lead|intern|administrator|officer|coordinator|technician|founder|executive|product|marketing|sales|operations|assistant|professor)\b/i;
const SCHOOL_PATTERN = /\b(?:university|college|institute|school|academy|polytechnic|conservatory|seminary)\b/i;
const DATE_TOKEN = "(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\\.?\\s+)?(?:19|20)\\d{2}(?:[-/](?:0?[1-9]|1[0-2]))?";
const DATE_RANGE_PATTERN = new RegExp(
  String.raw`\b(${DATE_TOKEN})\s*(?:-|–|—|to)\s*(${DATE_TOKEN}|present|current|now)\b`,
  "i",
);
const DEGREE_PATTERN = /\b(doctor of philosophy|doctorate|ph\.?d\.?|master(?:'s)?(?: of [a-z]+)?|m\.?b\.?a\.?|m\.?s\.?c?\.?|m\.?a\.?|m\.?eng\.?|bachelor(?:'s)?(?: of [a-z]+)?|b\.?s\.?c?\.?|b\.?a\.?|b\.?eng\.?|associate(?:'s)?(?: of [a-z]+)?|a\.?a\.?|a\.?s\.?|diploma|certificate|ged)(?![a-z])/i;

function normalizeHeading(value) {
  return value
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9 ]/gi, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

function readHeading(line) {
  const cleanLine = line.replace(/^\s*[•·▪◦*-]\s*/, "").trim();
  const delimiterIndex = cleanLine.search(/[:|]/);
  const heading = delimiterIndex === -1 ? cleanLine : cleanLine.slice(0, delimiterIndex);
  const normalized = normalizeHeading(heading);
  if (!SECTION_HEADINGS.has(normalized)) return null;
  return {
    field: SECTION_FIELD.get(normalized) || null,
    inlineText: delimiterIndex === -1 ? "" : cleanLine.slice(delimiterIndex + 1).trim(),
  };
}

function collectSections(lines) {
  const sections = new Map();
  let activeSection = null;
  for (const line of lines) {
    const heading = readHeading(line);
    if (heading) {
      activeSection = heading.field;
      if (activeSection && heading.inlineText) {
        const content = sections.get(activeSection) || [];
        content.push(heading.inlineText);
        sections.set(activeSection, content);
      }
      continue;
    }
    if (activeSection) {
      const content = sections.get(activeSection) || [];
      content.push(line);
      sections.set(activeSection, content);
    }
  }
  return sections;
}

function extractLabeledValue(lines, labels) {
  const labelPattern = labels.join("|");
  const pattern = new RegExp(`^\\s*(?:${labelPattern})\\s*[:\\-]\\s*(.+)$`, "i");
  return lines.map((line) => line.match(pattern)?.[1]?.trim() || "").find(Boolean) || "";
}

function extractDateRange(value) {
  const match = value.match(DATE_RANGE_PATTERN);
  if (!match) return null;
  const isCurrent = /^(?:present|current|now)$/i.test(match[2]);
  return {
    startDate: match[1].trim(),
    endDate: isCurrent ? "" : match[2].trim(),
    currentRole: isCurrent ? "Yes" : "No",
  };
}

function removeDates(value) {
  return value
    .replace(DATE_RANGE_PATTERN, " ")
    .replace(/\b(?:19|20)\d{2}\b/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^[,;|–—-]+|[,;|–—-]+$/g, "")
    .trim();
}

function stripBullet(line) {
  const match = line.match(/^\s*[•·▪◦*-]\s+(.+)$/);
  return match ? { isBullet: true, text: match[1].trim() } : { isBullet: false, text: line.trim() };
}

function splitName(value) {
  const parts = value.trim().split(/\s+/).filter(Boolean);
  if (parts.length < 2) return null;
  return {
    firstName: parts[0],
    middleName: parts.length > 2 ? parts.slice(1, -1).join(" ") : "",
    lastName: parts[parts.length - 1],
  };
}

function looksLikeName(line) {
  const value = line.trim();
  if (!value || value.length > 60 || /[@\d/:]/.test(value) || /https?:|www\./i.test(value)) return false;
  const parts = value.split(/\s+/);
  if (parts.length < 2 || parts.length > 4 || ROLE_TITLE_PATTERN.test(value)) return false;
  if (/resume|curriculum vitae|^cv$/i.test(value)) return false;
  return parts.every((part) => /^[A-Za-z][A-Za-z.'’-]*$/.test(part));
}

function isContactLine(line) {
  return /@|https?:\/\/|www\.|(?:email|phone|mobile|linkedin|portfolio)\s*:/i.test(line)
    || line.match(/\+?\d[\d\s().-]{7,}\d/);
}

function extractHeaderDetails(lines, fullText) {
  const firstHeading = lines.findIndex((line) => readHeading(line));
  const headerLines = lines.slice(0, firstHeading === -1 ? 8 : firstHeading).slice(0, 10);
  const labeledName = extractLabeledValue(headerLines, ["full name", "name"]);
  const nameLine = labeledName || headerLines.find(looksLikeName) || "";
  const name = splitName(nameLine);
  const nameIndex = headerLines.indexOf(nameLine);
  const titleLine = headerLines
    .slice(nameIndex >= 0 ? nameIndex + 1 : 0)
    .find((line) => ROLE_TITLE_PATTERN.test(line) && line.length <= 100 && !isContactLine(line));
  const labeledLocation = extractLabeledValue(headerLines, ["location", "address", "based in"]);
  const contactLocation = headerLines
    .flatMap((line) => line.split("|"))
    .map((line) => line.trim())
    .find((line) => line.includes(",") && !isContactLine(line) && line !== nameLine && line !== titleLine) || "";
  const regionalLocation = contactLocation.match(/^([^,]+),\s*([A-Z]{2})(?:,\s*(.+))?$/);
  const city = extractLabeledValue(headerLines, ["city"])
    || labeledLocation
    || regionalLocation?.[1]
    || contactLocation
    || "";

  const urls = fullText.match(/https?:\/\/[^\s)<>]+/gi) || [];
  const linkedin = urls.find((url) => /linkedin\.com\/(?:in|pub)\//i.test(url))
    ?.replace(/[.,;]+$/, "") || "";
  const portfolio = urls.find((url) => !/linkedin\.com\//i.test(url))
    ?.replace(/[.,;]+$/, "") || "";

  return {
    ...(name || {}),
    resumeHeadline: titleLine || "",
    city,
    state: extractLabeledValue(headerLines, ["state", "province"]) || regionalLocation?.[2] || "",
    country: extractLabeledValue(headerLines, ["country"]) || regionalLocation?.[3] || "",
    portfolio,
    linkedin,
  };
}

function splitRoleHeader(value) {
  const header = removeDates(value);
  const atMatch = header.match(/^(.+?)\s+at\s+(.+)$/i);
  if (atMatch) return { title: atMatch[1].trim(), company: atMatch[2].trim(), location: "" };

  const parts = header.split(/\s*\|\s*|\s*;\s*|\s+[-–—]\s+/).map((part) => part.trim()).filter(Boolean);
  if (parts.length === 0) return { title: "", company: "", location: "" };
  if (parts.length === 1) return { title: parts[0], company: "", location: "" };

  const titleIndex = parts.findIndex((part) => ROLE_TITLE_PATTERN.test(part));
  const resolvedTitleIndex = titleIndex < 0 ? 0 : titleIndex;
  const companyIndex = resolvedTitleIndex === 0 ? 1 : 0;
  const remainder = parts.filter((_, index) => index !== resolvedTitleIndex && index !== companyIndex);
  return {
    title: parts[resolvedTitleIndex],
    company: parts[companyIndex] || "",
    location: remainder.join(", "),
  };
}

function createExperience(headerLines, dateRange) {
  const parsed = splitRoleHeader(headerLines.join(" | "));
  return {
    company: parsed.company,
    title: parsed.title,
    location: parsed.location,
    industry: "",
    currentRole: dateRange?.currentRole || "No",
    startDate: dateRange?.startDate || "",
    endDate: dateRange?.endDate || "",
    highlights: [],
    skills: [],
    bullets: [],
  };
}

function looksLikeRoleHeader(line) {
  return line.length <= 120
    && !/[.!?]/.test(line)
    && (/\s+at\s+/i.test(line) || line.includes("|") || ROLE_TITLE_PATTERN.test(line));
}

function parseExperience(lines) {
  const experiences = [];
  let pendingHeader = [];
  let current = null;

  const saveCurrent = () => {
    if (current && (current.title || current.company || current.highlights.length)) {
      current.bullets = [...current.highlights];
      experiences.push(current);
    }
    current = null;
  };

  for (const line of lines) {
    const bullet = stripBullet(line);
    const dateRange = bullet.isBullet ? null : extractDateRange(line);
    if (dateRange) {
      saveCurrent();
      const inlineHeader = removeDates(line);
      const headerLines = [...pendingHeader, inlineHeader].filter(Boolean);
      current = createExperience(headerLines, dateRange);
      pendingHeader = [];
      continue;
    }

    if (bullet.isBullet) {
      if (!current && pendingHeader.length && looksLikeRoleHeader(pendingHeader.join(" "))) {
        current = createExperience(pendingHeader, null);
        pendingHeader = [];
      }
      if (current && bullet.text) current.highlights.push(bullet.text);
      continue;
    }

    if (!bullet.text) continue;
    if (current && current.highlights.length && looksLikeRoleHeader(bullet.text)) {
      saveCurrent();
      pendingHeader = [bullet.text];
    } else if (current) {
      if (current.highlights.length) {
        const lastIndex = current.highlights.length - 1;
        current.highlights[lastIndex] = `${current.highlights[lastIndex]} ${bullet.text}`;
      } else {
        current.highlights.push(bullet.text);
      }
    } else {
      pendingHeader.push(bullet.text);
    }
  }

  saveCurrent();
  return experiences.slice(0, 25);
}

function parseDegree(value) {
  const degreeMatch = value.match(DEGREE_PATTERN);
  if (!degreeMatch) return { degree: "", fieldOfStudy: "" };
  const remainder = value.slice(degreeMatch.index + degreeMatch[0].length).trim();
  const fieldMatch = value.match(/\b(?:major(?:ed)? in|field(?: of study)?\s*:?|in)\s+([^,|;]+)/i);
  const fieldOfStudy = fieldMatch?.[1]?.trim()
    || remainder.replace(/^[\s,:|–—-]+/, "").replace(/[,|;]+$/, "").trim();
  return {
    degree: degreeMatch[0].trim(),
    fieldOfStudy: SCHOOL_PATTERN.test(fieldOfStudy) ? "" : fieldOfStudy,
  };
}

function splitEducationLine(line) {
  return line.split(/\s*\|\s*|\s*;\s*|\s+[-–—]\s+|,\s*/).map((part) => part.trim()).filter(Boolean);
}

function parseEducation(lines) {
  const entries = [];
  let current = null;

  const startEntry = (institution = "") => ({
    institution,
    school: institution,
    degree: "",
    fieldOfStudy: "",
    startDate: "",
    graduationDate: "",
    year: "",
  });
  const saveCurrent = () => {
    if (current && (current.institution || current.degree || current.graduationDate)) entries.push(current);
    current = null;
  };

  for (const line of lines) {
    const dateRange = extractDateRange(line);
    const parts = splitEducationLine(removeDates(line));
    const schoolPart = parts.find((part) => SCHOOL_PATTERN.test(part)) || "";
    const degreePart = parts.find((part) => DEGREE_PATTERN.test(part)) || "";
    const singleYear = line.match(/\b(?:19|20)\d{2}\b/g)?.at(-1) || "";

    if (schoolPart && current?.institution && (current.degree || current.graduationDate)) saveCurrent();
    if (degreePart && current?.degree && current.institution) {
      const institution = current.institution;
      saveCurrent();
      current = startEntry(institution);
    }
    if (!current) current = startEntry();

    if (schoolPart) {
      current.institution = schoolPart.replace(DATE_RANGE_PATTERN, "").trim();
      current.school = current.institution;
    }
    if (degreePart) {
      const parsedDegree = parseDegree(degreePart);
      current.degree = parsedDegree.degree;
      current.fieldOfStudy = parsedDegree.fieldOfStudy
        || parts.find((part) => part !== degreePart && part !== schoolPart && !DEGREE_PATTERN.test(part))
        || "";
    }
    if (!schoolPart && !degreePart && !dateRange && !singleYear && current.degree && !current.fieldOfStudy) {
      current.fieldOfStudy = parts[0] || "";
    } else if (!schoolPart && !degreePart && !dateRange && !singleYear && !current.institution) {
      current.institution = parts.join(" ");
      current.school = current.institution;
    }
    if (dateRange) {
      current.startDate = dateRange.startDate;
      current.graduationDate = dateRange.endDate || dateRange.startDate;
      current.year = current.graduationDate;
    } else if (singleYear) {
      current.graduationDate = singleYear;
      current.year = singleYear;
    }
  }

  saveCurrent();
  return entries
    .filter((entry) => entry.institution || entry.degree)
    .slice(0, 25);
}

function parseSkills(lines) {
  const skills = lines
    .join("\n")
    .split(/[\r\n,;|•·]+/)
    .map((skill) => skill.replace(/^[^:]{1,30}:\s*/, "").replace(/^[\s\-*]+|[\s\-*]+$/g, "").trim())
    .filter((skill) => skill.length > 1 && skill.length <= 80);
  return [...new Set(skills)].slice(0, 100);
}

export function parseResumeProfile(value) {
  const text = String(value || "").replace(/\u0000/g, "").trim();
  if (!text) throw new Error("No readable text was found in the selected resume.");

  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const sections = collectSections(lines);
  const header = extractHeaderDetails(lines, text);
  const email = text.match(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i)?.[0] || "";
  const phone = lines
    .flatMap((line) => line.match(/\+?\d[\d\s().-]{7,}\d/g) || [])
    .find((candidate) => {
      const digitCount = candidate.replace(/\D/g, "").length;
      return digitCount >= 9 && digitCount <= 15;
    }) || "";
  const skills = parseSkills(sections.get("skills") || []);
  const languages = [...new Set((sections.get("languages") || [])
    .join("\n")
    .split(/[\r\n,;|•·]+/)
    .map((language) => language.replace(/^[\s\-*]+|[\s\-*]+$/g, "").trim())
    .filter((language) => language.length > 1))].join(", ");

  return {
    text,
    email,
    phone,
    ...header,
    summary: (sections.get("summary") || []).join("\n").trim(),
    skills,
    experience: parseExperience(sections.get("experience") || []),
    education: parseEducation(sections.get("education") || []),
    languages,
  };
}
