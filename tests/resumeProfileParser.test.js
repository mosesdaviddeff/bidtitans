import assert from "node:assert/strict";
import test from "node:test";
import { parseResumeProfile } from "../src/resumeProfileParser.js";

test("extracts profile details, experience, education, and languages", () => {
  const parsed = parseResumeProfile([
    "Alex Morgan",
    "Senior Software Engineer",
    "alex@example.com",
    "+233 24 123 4567",
    "https://www.linkedin.com/in/alex-morgan",
    "https://alexmorgan.dev",
    "Location: Accra, Ghana",
    "Professional Summary",
    "Experienced engineer who builds reliable web platforms.",
    "Skills",
    "React, TypeScript, Node.js",
    "Professional Experience",
    "Senior Software Engineer | Acme Labs | Accra | Jan 2022 \u2013 Present",
    "\u2022 Led the payments team and improved reliability.",
    "Software Developer at Beta Systems | 2019 - Dec 2021",
    "\u2022 Built internal tools for operations.",
    "Education",
    "Bachelor of Science in Computer Science | University of Ghana | 2015 - 2019",
    "University of Cape Coast",
    "Master of Science in Data Science",
    "2020 - 2022",
    "Languages",
    "English (Fluent), Twi (Native)",
  ].join("\n"));

  assert.equal(parsed.firstName, "Alex");
  assert.equal(parsed.lastName, "Morgan");
  assert.equal(parsed.resumeHeadline, "Senior Software Engineer");
  assert.equal(parsed.email, "alex@example.com");
  assert.equal(parsed.phone, "+233 24 123 4567");
  assert.equal(parsed.city, "Accra, Ghana");
  assert.equal(parsed.portfolio, "https://alexmorgan.dev");
  assert.deepEqual(parsed.skills, ["React", "TypeScript", "Node.js"]);
  assert.equal(parsed.experience.length, 2);
  assert.deepEqual(
    parsed.experience.map(({ title, company, startDate, endDate, currentRole }) => ({
      title,
      company,
      startDate,
      endDate,
      currentRole,
    })),
    [
      {
        title: "Senior Software Engineer",
        company: "Acme Labs",
        startDate: "Jan 2022",
        endDate: "",
        currentRole: "Yes",
      },
      {
        title: "Software Developer",
        company: "Beta Systems",
        startDate: "2019",
        endDate: "Dec 2021",
        currentRole: "No",
      },
    ],
  );
  assert.equal(parsed.experience[0].highlights[0], "Led the payments team and improved reliability.");
  assert.deepEqual(
    parsed.education.map(({ degree, fieldOfStudy, institution, startDate, graduationDate }) => ({
      degree,
      fieldOfStudy,
      institution,
      startDate,
      graduationDate,
    })),
    [
      {
        degree: "Bachelor of Science",
        fieldOfStudy: "Computer Science",
        institution: "University of Ghana",
        startDate: "2015",
        graduationDate: "2019",
      },
      {
        degree: "Master of Science",
        fieldOfStudy: "Data Science",
        institution: "University of Cape Coast",
        startDate: "2020",
        graduationDate: "2022",
      },
    ],
  );
  assert.equal(parsed.languages, "English (Fluent), Twi (Native)");
});

test("leaves unrecognized profile sections empty instead of inventing details", () => {
  const parsed = parseResumeProfile("Alex Morgan\nSoftware Engineer\nA short resume with no structured sections.");

  assert.deepEqual(parsed.experience, []);
  assert.deepEqual(parsed.education, []);
  assert.deepEqual(parsed.skills, []);
  assert.equal(parsed.summary, "");
});

test("extracts work and education from a resume with ISO dates and contact-line details", () => {
  const parsed = parseResumeProfile([
    "Jared Benedict",
    "Senior Software Engineer",
    "jared@example.com | 555-123-4567 | Dallas, TX | https://linkedin.com/in/jared",
    "Professional Summary",
    "Experienced engineer building reliable products.",
    "Skills",
    "Languages & Frameworks: React, TypeScript",
    "Professional Experience",
    "Software Engineer",
    "Company 1 | Dallas, TX",
    "2020-01 - 2023-01",
    "Designed and delivered scalable services.",
    "Built tools for product teams. Improved deployment speed and",
    "reliability.",
    "Software Engineer",
    "Company 2 | Dallas, TX",
    "2023-02 - Present",
    "Improved platform reliability.",
    "Education",
    "Bachelor of Science, Computer Science",
    "Example University",
    "2010 - 2014",
  ].join("\n"));

  assert.equal(parsed.firstName, "Jared");
  assert.equal(parsed.lastName, "Benedict");
  assert.equal(parsed.email, "jared@example.com");
  assert.equal(parsed.phone, "555-123-4567");
  assert.equal(parsed.city, "Dallas");
  assert.equal(parsed.state, "TX");
  assert.equal(parsed.experience.length, 2);
  assert.deepEqual(
    parsed.experience.map(({ title, company, location, startDate, endDate, currentRole }) => ({
      title,
      company,
      location,
      startDate,
      endDate,
      currentRole,
    })),
    [
      {
        title: "Software Engineer",
        company: "Company 1",
        location: "Dallas, TX",
        startDate: "2020-01",
        endDate: "2023-01",
        currentRole: "No",
      },
      {
        title: "Software Engineer",
        company: "Company 2",
        location: "Dallas, TX",
        startDate: "2023-02",
        endDate: "",
        currentRole: "Yes",
      },
    ],
  );
  assert.equal(
    parsed.experience[0].highlights[0],
    "Designed and delivered scalable services. Built tools for product teams. Improved deployment speed and reliability.",
  );
  assert.deepEqual(parsed.education, [
    {
      institution: "Example University",
      school: "Example University",
      degree: "Bachelor of Science",
      fieldOfStudy: "Computer Science",
      startDate: "2010",
      graduationDate: "2014",
      year: "2014",
    },
  ]);
});
