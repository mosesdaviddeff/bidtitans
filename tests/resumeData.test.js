import assert from "node:assert/strict";
import test from "node:test";
import { buildTailoredResumeData } from "../src/resumeData.js";

test("turns experience paragraphs into distinct resume bullets", () => {
  const data = buildTailoredResumeData({
    name: "Alex Morgan",
    profileData: {
      experience: [{
        title: "Software Engineer",
        highlights: [
          "Designed and delivered scalable services, improved reliability, mentored engineers, and collaborated across product teams. Reduced response time by 30%.",
          "Built tools for product teams. Improved deployment speed and reliability.",
        ],
      }],
    },
  });

  assert.deepEqual(data.experience[0].bullets, [
    "Designed and delivered scalable services",
    "improved reliability",
    "mentored engineers",
    "collaborated across product teams.",
    "Reduced response time by 30%.",
    "Built tools for product teams.",
    "Improved deployment speed and reliability.",
  ]);
});

test("preserves line-separated bullets and removes repeated highlights", () => {
  const data = buildTailoredResumeData({
    profileData: {
      experience: [{
        highlights: ["• Led a team of five.\n• Increased delivery speed by 20%.", "Led a team of five."],
      }],
    },
  });

  assert.deepEqual(data.experience[0].bullets, [
    "Led a team of five.",
    "Increased delivery speed by 20%.",
  ]);
});
