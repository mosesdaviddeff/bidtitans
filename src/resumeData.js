/**
 * Tailor the resume content based on bidder profile and target job
 */
const ACTION_VERBS = "achieved|automated|built|collaborated|created|delivered|designed|developed|drove|enhanced|established|executed|improved|increased|launched|led|managed|mentored|migrated|optimized|owned|reduced|refactored|replaced|scaled|shipped|streamlined|supported|transformed";

function toResumeBullets(value) {
  const entries = Array.isArray(value) ? value : [value];
  const bullets = entries
    .filter((entry) => typeof entry === "string")
    .flatMap((entry) => entry
      .split(/\r?\n|[•●▪◦]+/)
      .flatMap((line) => line.split(/(?<=[.!?])\s+(?=[A-Z0-9])/u))
      .flatMap((line) => line.split(/;\s*/))
      .flatMap((line) => line.split(new RegExp(`,\\s*(?=(?:and\\s+)?(?:${ACTION_VERBS})\\b)`, "i")))
      .map((bullet) => bullet
        .replace(new RegExp(`^\\s*and\\s+(?=(?:${ACTION_VERBS})\\b)`, "i"), "")
        .replace(/^\s*(?:[-*]\s+)?/, "")
        .trim())
      .filter(Boolean));
  const seen = new Set();
  return bullets.filter((bullet) => {
    const key = bullet.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function buildTailoredResumeData(bidder, job) {
  const profile = bidder.profileData || {};
  const firstName = profile.firstName || bidder.name?.split(" ")[0] || "";
  const lastName = profile.lastName || bidder.name?.split(" ").slice(1).join(" ") || "";
  const fullName = `${firstName} ${lastName}`.trim() || bidder.name || "Candidate";

  const email = profile.email || bidder.email || "";
  const phone = profile.phone || "";
  const location = [profile.city, profile.state, profile.country].filter(Boolean).join(", ") || bidder.location || "";
  const linkedin = profile.linkedin || "";
  const portfolio = profile.portfolio || "";

  // Headline: Prefer job title or bidder's resume headline
  const headline = profile.resumeHeadline || job?.title || bidder.titles || "Software Engineer";

  // Skill matching:
  const jobSkills = Array.isArray(job?.skills) ? job.skills : [];
  let bidderSkills = [];
  if (Array.isArray(profile.skills)) {
    bidderSkills = profile.skills;
  } else if (typeof bidder.skills === "string") {
    bidderSkills = bidder.skills.split(",").map((s) => s.trim()).filter(Boolean);
  }

  const matchingSkills = bidderSkills.filter((s) =>
    jobSkills.some((j) => j.toLowerCase() === s.toLowerCase())
  );
  const otherSkills = bidderSkills.filter(
    (s) => !matchingSkills.some((m) => m.toLowerCase() === s.toLowerCase())
  );
  const orderedSkills = [...matchingSkills, ...otherSkills];

  const summary = profile.summary || "";
  const experience = Array.isArray(profile.experience)
    ? profile.experience.map((item) => {
        const dates = item.dates || [item.startDate, item.endDate || (item.currentRole === "Yes" ? "Present" : "")]
          .filter(Boolean)
          .join(" - ");
        const highlights = Array.isArray(item.highlights) && item.highlights.length
          ? item.highlights
          : item.bullets;
        return { ...item, dates, bullets: toResumeBullets(highlights) };
      })
    : [];
  const education = Array.isArray(profile.education)
    ? profile.education.map((item) => ({
        ...item,
        institution: item.institution || item.school || "",
        dateRange: [item.startDate, item.graduationDate || item.year].filter(Boolean).join(" - "),
      }))
    : [];
  const skillGroups = Array.isArray(profile.skillGroups) && profile.skillGroups.length
    ? profile.skillGroups
        .filter((group) => group?.label && Array.isArray(group.skills) && group.skills.length)
        .map((group) => ({ label: group.label, skills: group.skills }))
    : (() => {
        const categories = [
        { label: "Backend & Languages:", pattern: /microservice|rest|api|event-driven|concurren|fault-tolerant|backend|object-oriented|design pattern|java\b|c#|c\+\+|python|node|\.net|spring|express|javascript|typescript|ruby|golang|\bgo\b|rust|php|swift|kotlin|react|angular|vue|django|flask|graphql/i },
        { label: "Cloud & DevOps / CI-CD:", pattern: /cloud|aws|azure|gcp|serverless|lambda|docker|kubernetes|container|devops|ci\/?cd|github actions|gitlab ci|jenkins|azure devops|terraform|cloudformation|monitor|observability|deployment|pipeline/i },
        { label: "Databases & Data Modeling:", pattern: /sql|no.?sql|database|postgres|mysql|oracle|mongo|redis|warehouse|etl|spark|hadoop|data|kafka|rabbitmq|message queue|schema|query|index|caching/i },
        { label: "Security & Privacy:", pattern: /security|privacy|owasp|auth|oauth|openid|jwt|tls|https|encrypt|secret|rbac|audit|iam|identity|access control/i },
        ];
        const groups = categories.map((category) => ({
          label: category.label,
          skills: orderedSkills.filter((skill) => category.pattern.test(skill)),
        })).filter((group) => group.skills.length);
        const categorized = new Set(groups.flatMap((group) => group.skills));
        const otherSkills = orderedSkills.filter((skill) => !categorized.has(skill));
        if (otherSkills.length) groups.push({ label: "Additional Skills:", skills: otherSkills });
        if (!groups.length && orderedSkills.length) {
          groups.push({ label: "Technical Skills:", skills: orderedSkills });
        }
        return groups;
      })();

  return {
    fullName,
    headline,
    email,
    phone,
    location,
    linkedin,
    portfolio,
    summary,
    matchingSkills,
    orderedSkills,
    skillGroups,
    experience,
    education,
  };
}

