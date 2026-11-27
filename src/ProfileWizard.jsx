import { useState } from "react";
import { extractResumeProfile } from "./resumeIngestion.js";

export function ProfileWizard({
  bidder,
  onSave,
  readOnly = false,
  requireComplete = false,
  saveLabel = "Save profile",
  showPasswordField = true,
}) {
  const [activeStep, setActiveStep] = useState("basics"); // 'basics' | 'experience' | 'education'
  const [copied, setCopied] = useState(false);
  const [savedNotice, setSavedNotice] = useState("");
  const [saveError, setSaveError] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [resumeFile, setResumeFile] = useState(null);
  const [isIngestingResume, setIsIngestingResume] = useState(false);

  const initialProfile = {
    firstName: bidder?.name?.split(" ")[0] || "",
    middleName: "",
    lastName: bidder?.name?.split(" ").slice(1).join(" ") || "",
    preferredName: "",
    email: bidder?.email || "",
    phone: "",
    linkedin: "",
    portfolio: "",
    status: "Active",
    resumeHeadline: bidder?.titles || "",
    template: "Default renderer (no template)",
    summary: "",
    additionalInfo: "",
    expertise: [],
    street: "",
    city: bidder?.location?.split(",")[0]?.trim() || "",
    state: bidder?.location?.split(",")[1]?.trim() || "",
    zip: "",
    country: "",
    authorizedInUs: "",
    requiresSponsorship: "",
    visaType: "",
    gender: "",
    race: "",
    veteranStatus: "",
    disabilityStatus: "",
    sexualOrientation: "",
    transgender: "",
    firstGenCollege: "",
    resumeText: "",
    coverLetterText: "",
    experience: [],
    education: [],
    skills: bidder?.skills ? bidder.skills.split(",").map((s) => s.trim()).filter(Boolean) : [],
    languages: "",
    ...(bidder?.profileData || {}),
  };

  const [formData, setFormData] = useState(initialProfile);

  const update = (key, value) => {
    if (readOnly) return;
    setFormData((prev) => ({ ...prev, [key]: value }));
  };

  const handleCopyProfile = () => {
    const text = JSON.stringify(formData, null, 2);
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const handleSave = async (e) => {
    if (e) e.preventDefault();
    if (readOnly || !onSave) return;
    setSavedNotice("");
    setSaveError("");
    if (requireComplete) {
      const skills = Array.isArray(formData.skills)
        ? formData.skills
        : String(formData.skills || "").split(",").map((skill) => skill.trim()).filter(Boolean);
      if (!formData.resumeHeadline.trim() || !formData.summary.trim() || skills.length === 0) {
        setSaveError("Add a resume headline, professional summary, and at least one skill before creating this bidder.");
        return;
      }
    }

    const updatedBidder = {
      ...bidder,
      name: `${formData.firstName} ${formData.lastName}`.trim() || bidder.name,
      titles: formData.resumeHeadline || bidder.titles,
      location: [formData.city, formData.state, formData.country].filter(Boolean).join(", ") || bidder.location,
      skills: Array.isArray(formData.skills) ? formData.skills.join(", ") : formData.skills,
      profileData: formData,
      password: newPassword.trim() ? newPassword.trim() : undefined,
    };

    const savedBidder = await onSave(updatedBidder);
    if (!savedBidder) return;
    setNewPassword("");
    setSavedNotice(newPassword.trim() ? "Profile and password updated successfully." : "Profile saved successfully.");
    setTimeout(() => setSavedNotice(""), 3500);
  };

  const handleResumeIngestion = async () => {
    setSavedNotice("");
    setSaveError("");
    setIsIngestingResume(true);
    try {
      const imported = await extractResumeProfile(resumeFile);
      setFormData((previous) => ({
        ...previous,
        resumeText: imported.text,
        firstName: imported.firstName || previous.firstName,
        middleName: imported.middleName || previous.middleName,
        lastName: imported.lastName || previous.lastName,
        resumeHeadline: imported.resumeHeadline || previous.resumeHeadline,
        email: previous.email || imported.email,
        phone: imported.phone || previous.phone,
        linkedin: imported.linkedin || previous.linkedin,
        portfolio: imported.portfolio || previous.portfolio,
        city: imported.city || previous.city,
        state: imported.state || previous.state,
        country: imported.country || previous.country,
        summary: imported.summary || previous.summary,
        skills: imported.skills.length ? imported.skills : previous.skills,
        experience: imported.experience.length ? imported.experience : previous.experience,
        education: imported.education.length ? imported.education : previous.education,
        languages: imported.languages || previous.languages,
      }));
      setActiveStep("basics");
      setSavedNotice("Resume ingested. Review the filled profile details, including experience and education, then save.");
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : "Could not read the selected resume.");
    } finally {
      setIsIngestingResume(false);
    }
  };

  // Expertise tag handlers
  const addExpertiseTag = () => {
    if (readOnly) return;
    setFormData((prev) => ({
      ...prev,
      expertise: [...(prev.expertise || []), { domain: "Product Engineering", subDomain: "Full Stack", level: "Senior (L3)" }],
    }));
  };

  const updateExpertiseTag = (index, field, value) => {
    if (readOnly) return;
    const next = [...(formData.expertise || [])];
    next[index] = { ...next[index], [field]: value };
    setFormData((prev) => ({ ...prev, expertise: next }));
  };

  const removeExpertiseTag = (index) => {
    if (readOnly) return;
    setFormData((prev) => ({
      ...prev,
      expertise: prev.expertise.filter((_, i) => i !== index),
    }));
  };

  // Experience handlers
  const addExperience = () => {
    if (readOnly) return;
    setFormData((prev) => ({
      ...prev,
      experience: [
        ...(prev.experience || []),
        {
          company: "",
          title: "",
          location: "",
          industry: "",
          currentRole: "No",
          startDate: "",
          endDate: "",
          highlights: [],
          skills: [],
          bullets: [""],
        },
      ],
    }));
  };

  const updateExperience = (index, field, value) => {
    if (readOnly) return;
    const next = [...(formData.experience || [])];
    next[index] = { ...next[index], [field]: value };
    setFormData((prev) => ({ ...prev, experience: next }));
  };

  const removeExperience = (index) => {
    if (readOnly) return;
    setFormData((prev) => ({
      ...prev,
      experience: prev.experience.filter((_, i) => i !== index),
    }));
  };

  // Education handlers
  const addEducation = () => {
    if (readOnly) return;
    setFormData((prev) => ({
      ...prev,
      education: [
        ...(prev.education || []),
        {
          institution: "",
          degree: "",
          fieldOfStudy: "",
          startDate: "",
          graduationDate: "",
          school: "",
          year: "",
        },
      ],
    }));
  };

  const updateEducation = (index, field, value) => {
    if (readOnly) return;
    const next = [...(formData.education || [])];
    next[index] = { ...next[index], [field]: value };
    setFormData((prev) => ({ ...prev, education: next }));
  };

  const removeEducation = (index) => {
    if (readOnly) return;
    setFormData((prev) => ({
      ...prev,
      education: prev.education.filter((_, i) => i !== index),
    }));
  };

  return (
    <div className="card grid" style={{ padding: 28, gap: 20, background: "var(--surface)", borderRadius: 14 }}>
      {/* Wizard Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
        <div>
          <h2 style={{ margin: "0 0 4px", fontSize: 20, fontWeight: 700 }}>Profile Wizard</h2>
          <div className="mut">Step through the essentials. Save anytime.</div>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          {saveError && <span role="alert" className="b r">{saveError}</span>}
          {savedNotice && <span className="b g">{savedNotice}</span>}
          <button className="btn" type="button" onClick={handleCopyProfile}>
            {copied ? "Copied!" : "Copy profile"}
          </button>
          {!readOnly && showPasswordField && (
            <button className="btn dark" type="button" onClick={handleSave}>
              {saveLabel}
            </button>
          )}
        </div>
      </div>

      {/* Mode Notice Banner */}
      <div style={{ background: "var(--surface-soft)", border: "1px solid var(--line)", borderRadius: 8, padding: "10px 16px", fontSize: 13, color: "var(--mut)" }}>
        {readOnly
          ? "Read-only mode: bidders can view profile details but cannot edit."
          : "Admin edit mode: customize this bidder's full profile, keywords, and work history for tailored resumes."}
      </div>

      {/* Step Pills */}
      <div style={{ display: "flex", gap: 10, borderBottom: "1px solid var(--line)", paddingBottom: 16 }}>
        <button
          type="button"
          className="btn"
          style={{
            borderColor: activeStep === "basics" ? "var(--royal)" : "var(--line)",
            background: activeStep === "basics" ? "var(--royal)" : "var(--surface)",
            color: activeStep === "basics" ? "var(--white)" : "var(--ink)",
            fontWeight: activeStep === "basics" ? 600 : 500,
            borderRadius: 10,
          }}
          onClick={() => setActiveStep("basics")}
        >
          <div>
            <div>Basics</div>
            <div style={{ fontSize: 11, opacity: 0.75 }}>Contact info + work authorization</div>
          </div>
        </button>

        <button
          type="button"
          className="btn"
          style={{
            borderColor: activeStep === "experience" ? "var(--royal)" : "var(--line)",
            background: activeStep === "experience" ? "var(--royal)" : "var(--surface)",
            color: activeStep === "experience" ? "var(--white)" : "var(--ink)",
            fontWeight: activeStep === "experience" ? 600 : 500,
            borderRadius: 10,
          }}
          onClick={() => setActiveStep("experience")}
        >
          <div>
            <div>Experience</div>
            <div style={{ fontSize: 11, opacity: 0.75 }}>Roles, responsibilities, highlights</div>
          </div>
        </button>

        <button
          type="button"
          className="btn"
          style={{
            borderColor: activeStep === "education" ? "var(--royal)" : "var(--line)",
            background: activeStep === "education" ? "var(--royal)" : "var(--surface)",
            color: activeStep === "education" ? "var(--white)" : "var(--ink)",
            fontWeight: activeStep === "education" ? 600 : 500,
            borderRadius: 10,
          }}
          onClick={() => setActiveStep("education")}
        >
          <div>
            <div>Education & Skills</div>
            <div style={{ fontSize: 11, opacity: 0.75 }}>Degrees, skills, and languages</div>
          </div>
        </button>
      </div>

      {/* STEP 1: BASICS */}
      {activeStep === "basics" && (
        <div className="grid" style={{ gap: 24 }}>
          {/* Names */}
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="mut">First name<input className="in" disabled={readOnly} value={formData.firstName} onChange={(e) => update("firstName", e.target.value)} /></label>
            <label className="mut">Middle name<input className="in" disabled={readOnly} value={formData.middleName} onChange={(e) => update("middleName", e.target.value)} /></label>
          </div>
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="mut">Last name<input className="in" disabled={readOnly} value={formData.lastName} onChange={(e) => update("lastName", e.target.value)} /></label>
            <label className="mut">Preferred name<input className="in" disabled={readOnly} value={formData.preferredName} onChange={(e) => update("preferredName", e.target.value)} /></label>
          </div>

          {/* Contact */}
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="mut">Email<input className="in" type="email" disabled={readOnly} value={formData.email} onChange={(e) => update("email", e.target.value)} /></label>
            <label className="mut">Phone<input className="in" disabled={readOnly} value={formData.phone} placeholder="+1 (555) 000-0000" onChange={(e) => update("phone", e.target.value)} /></label>
          </div>
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="mut">LinkedIn URL<input className="in" disabled={readOnly} value={formData.linkedin} placeholder="https://www.linkedin.com/in/username" onChange={(e) => update("linkedin", e.target.value)} /></label>
            <label className="mut">Portfolio URL<input className="in" disabled={readOnly} value={formData.portfolio} placeholder="https://myportfolio.dev" onChange={(e) => update("portfolio", e.target.value)} /></label>
          </div>

          {!readOnly && (
            <div style={{ background: "var(--surface-soft)", border: "1px solid var(--line)", borderRadius: 10, padding: 16 }}>
              <h3 style={{ margin: "0 0 4px", fontSize: 14, fontWeight: 600 }}>Bidder Login Credentials</h3>
              <div className="mut" style={{ marginBottom: 10 }}>
                Bidders sign in using this email and the password you assign here. Bidders cannot reset their password.
              </div>
              <div className="grid" style={{ gridTemplateColumns: "1.2fr 1fr" }}>
                <label className="mut">Assigned Email<input className="in" disabled value={formData.email} /></label>
                <label className="mut">Update / Reset Password (min 8 chars)
                  <input
                    className="in"
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Leave blank to keep current"
                    autoComplete="new-password"
                  />
                </label>
              </div>
            </div>
          )}

          {/* Headline & Status */}
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <label className="mut">Profile status
              <select className="in" disabled={readOnly} value={formData.status} onChange={(e) => update("status", e.target.value)}>
                <option value="Active">Active</option>
                <option value="Inactive">Inactive</option>
              </select>
            </label>
            <label className="mut">Resume headline
              <input className="in" disabled={readOnly} value={formData.resumeHeadline} onChange={(e) => update("resumeHeadline", e.target.value)} />
              <div style={{ fontSize: 11, color: "var(--mut)", marginTop: 4 }}>Shown below your name in generated resumes. Leave blank to use default.</div>
            </label>
          </div>

          <label className="mut">Resume template
            <select className="in" disabled={readOnly} value={formData.template} onChange={(e) => update("template", e.target.value)}>
              <option value="Default renderer (no template)">Default renderer (ATS-optimized)</option>
              <option value="Modern Tech Clean">Modern Tech Clean</option>
              <option value="Executive Single Column">Executive Single Column</option>
            </select>
          </label>

          <label className="mut">Professional summary
            <textarea className="in" style={{ minHeight: 90, padding: 10 }} disabled={readOnly} value={formData.summary} onChange={(e) => update("summary", e.target.value)} placeholder="Summary of expertise, tech stack, and achievements..." />
          </label>

          <label className="mut">Additional information
            <textarea className="in" style={{ minHeight: 70, padding: 10 }} disabled={readOnly} value={formData.additionalInfo} onChange={(e) => update("additionalInfo", e.target.value)} placeholder="Availability, clearance, travel preferences, portfolio notes, etc." />
          </label>

          {/* EXPERTISE TAGS */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 4px", fontSize: 15, fontWeight: 600 }}>Expertise</h3>
            <div className="mut" style={{ marginBottom: 12 }}>Set domain, optional sub-domain, and level tags for matching.</div>
            <div className="grid" style={{ gap: 10 }}>
              {formData.expertise?.map((tag, idx) => (
                <div key={idx} className="grid" style={{ gridTemplateColumns: "1.2fr 1.2fr 1.2fr auto", alignItems: "center" }}>
                  <input className="in" disabled={readOnly} placeholder="Domain (e.g. Product Engineering)" value={tag.domain} onChange={(e) => updateExpertiseTag(idx, "domain", e.target.value)} />
                  <input className="in" disabled={readOnly} placeholder="Sub-domain (e.g. Full Stack)" value={tag.subDomain} onChange={(e) => updateExpertiseTag(idx, "subDomain", e.target.value)} />
                  <select className="in" disabled={readOnly} value={tag.level} onChange={(e) => updateExpertiseTag(idx, "level", e.target.value)}>
                    <option value="Junior (L1)">Junior (L1)</option>
                    <option value="Mid (L2)">Mid (L2)</option>
                    <option value="Senior (L3)">Senior (L3)</option>
                    <option value="Staff / Lead (L4)">Staff / Lead (L4)</option>
                  </select>
                  {!readOnly && (
                    <button type="button" className="btn" style={{ padding: "0 10px", color: "var(--danger)" }} onClick={() => removeExpertiseTag(idx)}>✕</button>
                  )}
                </div>
              ))}
            </div>
            {!readOnly && (
              <button type="button" className="btn" style={{ marginTop: 10 }} onClick={addExpertiseTag}>
                + Add tag
              </button>
            )}
          </div>

          {/* ADDRESS */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 12px", fontSize: 15, fontWeight: 600 }}>Location</h3>
            <div className="grid" style={{ gridTemplateColumns: "2fr 1fr", marginBottom: 10 }}>
              <label className="mut">Street<input className="in" disabled={readOnly} value={formData.street} onChange={(e) => update("street", e.target.value)} /></label>
              <label className="mut">Country<input className="in" disabled={readOnly} value={formData.country} onChange={(e) => update("country", e.target.value)} /></label>
            </div>
            <div className="grid" style={{ gridTemplateColumns: "1.5fr 1fr 1fr" }}>
              <label className="mut">City<input className="in" disabled={readOnly} value={formData.city} onChange={(e) => update("city", e.target.value)} /></label>
              <label className="mut">State<input className="in" disabled={readOnly} value={formData.state} onChange={(e) => update("state", e.target.value)} /></label>
              <label className="mut">Zip<input className="in" disabled={readOnly} value={formData.zip} onChange={(e) => update("zip", e.target.value)} /></label>
            </div>
          </div>

          {/* WORK AUTHORIZATION */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 12px", fontSize: 15, fontWeight: 600 }}>Work Authorization</h3>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr 1fr" }}>
              <label className="mut">Authorized in US?
                <select className="in" disabled={readOnly} value={formData.authorizedInUs} onChange={(e) => update("authorizedInUs", e.target.value)}>
                  <option value="">Select</option>
                  <option value="Yes">Yes</option>
                  <option value="">Select</option>
                  <option value="No">No</option>
                </select>
              </label>
              <label className="mut">Requires sponsorship?
                <select className="in" disabled={readOnly} value={formData.requiresSponsorship} onChange={(e) => update("requiresSponsorship", e.target.value)}>
                  <option value="No">No</option>
                  <option value="Yes">Yes</option>
                </select>
              </label>
              <label className="mut">Visa type
                <input className="in" disabled={readOnly} value={formData.visaType} placeholder="e.g. Citizen, Green Card, H1B" onChange={(e) => update("visaType", e.target.value)} />
              </label>
            </div>
          </div>

          {/* EEO & DEMOGRAPHICS */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 4px", fontSize: 15, fontWeight: 600 }}>Equal Employment Opportunity</h3>
            <div className="mut" style={{ marginBottom: 12 }}>Optional self-identification information.</div>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", marginBottom: 10 }}>
              <label className="mut">Gender<input className="in" disabled={readOnly} value={formData.gender} onChange={(e) => update("gender", e.target.value)} /></label>
              <label className="mut">Race / Ethnicity<input className="in" disabled={readOnly} value={formData.race} onChange={(e) => update("race", e.target.value)} /></label>
            </div>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <label className="mut">Veteran status<input className="in" disabled={readOnly} value={formData.veteranStatus} onChange={(e) => update("veteranStatus", e.target.value)} /></label>
              <label className="mut">Disability status<input className="in" disabled={readOnly} value={formData.disabilityStatus} onChange={(e) => update("disabilityStatus", e.target.value)} /></label>
            </div>
          </div>

          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 4px", fontSize: 15, fontWeight: 600 }}>Demographics</h3>
            <div className="mut" style={{ marginBottom: 12 }}>Optional demographic fields for reporting.</div>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", marginBottom: 10 }}>
              <label className="mut">Sexual orientation<input className="in" disabled={readOnly} value={formData.sexualOrientation} onChange={(e) => update("sexualOrientation", e.target.value)} /></label>
              <label className="mut">Transgender<input className="in" disabled={readOnly} value={formData.transgender} onChange={(e) => update("transgender", e.target.value)} /></label>
            </div>
            <label className="mut">First-generation college<input className="in" disabled={readOnly} value={formData.firstGenCollege} onChange={(e) => update("firstGenCollege", e.target.value)} /></label>
          </div>

          {/* DOCUMENTS */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 4px", fontSize: 15, fontWeight: 600 }}>Documents</h3>
            <div className="mut" style={{ marginBottom: 12 }}>Store any resume or cover letter text for reuse.</div>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <label className="mut">Resume text<textarea className="in" style={{ minHeight: 90, padding: 10 }} disabled={readOnly} value={formData.resumeText} onChange={(e) => update("resumeText", e.target.value)} /></label>
              <label className="mut">Cover letter text<textarea className="in" style={{ minHeight: 90, padding: 10 }} disabled={readOnly} value={formData.coverLetterText} onChange={(e) => update("coverLetterText", e.target.value)} /></label>
            </div>
          </div>
        </div>
      )}

      {/* STEP 2: EXPERIENCE */}
      {activeStep === "experience" && (
        <div className="grid" style={{ gap: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>Work experience</h3>
              <div className="mut" style={{ marginTop: 4 }}>Include 2-4 quantifiable bullets per role.</div>
            </div>
            {!readOnly && (
              <button type="button" className="btn" onClick={addExperience} style={{ minHeight: 36, color: "var(--mut)" }}>
                <span style={{ color: "var(--royal)", fontSize: 18, marginRight: 7 }}>+</span> Add role
              </button>
            )}
          </div>

          {formData.experience?.map((exp, idx) => (
            <div key={idx} className="card grid" style={{ padding: 18, gap: 14, border: "1px solid var(--line)", borderRadius: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ fontSize: 12, color: "var(--mut)", textTransform: "uppercase" }}>
                  {(exp.title || `Role #${idx + 1}`).toString()}
                </strong>
                {!readOnly && (
                  <button type="button" className="btn" aria-label="Remove role" style={{ minHeight: 32, padding: "0 8px", border: 0, color: "var(--danger)" }} onClick={() => removeExperience(idx)}>
                    &#128465;
                  </button>
                )}
              </div>
              <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <label className="mut">Company
                  <input className="in" disabled={readOnly} value={exp.company} onChange={(e) => updateExperience(idx, "company", e.target.value)} placeholder="Integration Innovation, Inc" />
                </label>
                <label className="mut">Title
                  <input className="in" disabled={readOnly} value={exp.title} onChange={(e) => updateExperience(idx, "title", e.target.value)} placeholder="Senior Software Engineer" />
                </label>
              </div>
              <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <label className="mut">Location
                  <input className="in" disabled={readOnly} value={exp.location} onChange={(e) => updateExperience(idx, "location", e.target.value)} placeholder="Huntsville, Alabama" />
                </label>
                <label className="mut">Industry
                  <select className="in" disabled={readOnly} value={exp.industry || ""} onChange={(e) => updateExperience(idx, "industry", e.target.value)}>
                    <option value="">Auto-detect on save</option>
                    <option value="Software Engineering">Software Engineering</option>
                    <option value="Defense">Defense</option>
                    <option value="Healthcare">Healthcare</option>
                    <option value="Finance">Finance</option>
                  </select>
                  <div style={{ fontSize: 11, color: "var(--mut)", marginTop: 4 }}>Will be detected from this experience on save.</div>
                </label>
              </div>
              <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <label className="mut">Current role?
                  <select className="in" disabled={readOnly} value={exp.currentRole || "No"} onChange={(e) => updateExperience(idx, "currentRole", e.target.value)}>
                    <option value="Yes">Yes</option>
                    <option value="No">No</option>
                  </select>
                </label>
                <label className="mut">Start date
                  <input className="in" type="text" disabled={readOnly} value={exp.startDate || exp.dates || ""} onChange={(e) => updateExperience(idx, "startDate", e.target.value)} placeholder="2023-06" />
                </label>
              </div>
              <label className="mut">End date
                <input className="in" type="text" disabled={readOnly} value={exp.endDate || ""} onChange={(e) => updateExperience(idx, "endDate", e.target.value)} placeholder="Leave blank for current role" />
              </label>
              <label className="mut">Highlights (one per line)
                <textarea
                  className="in"
                  style={{ minHeight: 72, padding: 10 }}
                  disabled={readOnly}
                  value={Array.isArray(exp.highlights) ? exp.highlights.join("\n") : (Array.isArray(exp.bullets) ? exp.bullets.join("\n") : "")}
                  onChange={(e) => {
                    const highlights = e.target.value.split("\n");
                    const next = [...(formData.experience || [])];
                    next[idx] = { ...next[idx], highlights, bullets: highlights };
                    setFormData((prev) => ({ ...prev, experience: next }));
                  }}
                />
                <div style={{ fontSize: 11, color: "var(--mut)", marginTop: 4 }}>
                  Each line becomes a bullet; paragraphs are split into separate points in the resume.
                </div>
              </label>
              <label className="mut">Skills used (comma separated)
                <input
                  className="in"
                  disabled={readOnly}
                  value={Array.isArray(exp.skills) ? exp.skills.join(", ") : exp.skills || ""}
                  onChange={(e) => updateExperience(idx, "skills", e.target.value.split(",").map((skill) => skill.trim()).filter(Boolean))}
                />
              </label>
            </div>
          ))}
          {(!formData.experience || formData.experience.length === 0) && readOnly && (
            <div className="card" style={{ padding: 24, textAlign: "center", color: "var(--mut)" }}>No work experience has been added.</div>
          )}
        </div>
      )}

      {/* STEP 3: EDUCATION & SKILLS */}
      {activeStep === "education" && (
        <div className="grid" style={{ gap: 16 }}>
          {/* Degrees */}
          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 12 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>Education</h3>
              </div>
              {!readOnly && (
                <button type="button" className="btn" onClick={addEducation} style={{ minHeight: 36, color: "var(--mut)" }}>
                  <span style={{ color: "var(--royal)", fontSize: 18, marginRight: 7 }}>+</span> Add education
                </button>
              )}
            </div>

            <div className="grid" style={{ gap: 12 }}>
              {formData.education?.map((edu, idx) => (
                <div key={idx} className="card" style={{ padding: 18, border: "1px solid var(--line)", borderRadius: 10 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                    <strong style={{ fontSize: 12, color: "var(--mut)", textTransform: "uppercase" }}>Education {idx + 1}</strong>
                    {!readOnly && (
                      <button type="button" className="btn" aria-label="Remove education" style={{ minHeight: 32, padding: "0 8px", border: 0, color: "var(--danger)" }} onClick={() => removeEducation(idx)}>
                        &#128465;
                      </button>
                    )}
                  </div>
                  <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                    <label className="mut">Institution
                      <input className="in" disabled={readOnly} placeholder="Johns Hopkins University" value={edu.institution || edu.school || ""} onChange={(e) => updateEducation(idx, "institution", e.target.value)} />
                    </label>
                    <label className="mut">Degree
                      <input className="in" disabled={readOnly} placeholder="Bachelor's Degree" value={edu.degree} onChange={(e) => updateEducation(idx, "degree", e.target.value)} />
                    </label>
                  </div>
                  <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 12 }}>
                    <label className="mut">Field of study
                      <input className="in" disabled={readOnly} placeholder="Computer Science" value={edu.fieldOfStudy || ""} onChange={(e) => updateEducation(idx, "fieldOfStudy", e.target.value)} />
                    </label>
                    <label className="mut">Start date
                      <input className="in" disabled={readOnly} placeholder="2012" value={edu.startDate || ""} onChange={(e) => updateEducation(idx, "startDate", e.target.value)} />
                    </label>
                  </div>
                  <div style={{ marginTop: 12 }}>
                    <label className="mut">Graduation date
                      <input className="in" disabled={readOnly} placeholder="2016" value={edu.graduationDate || edu.year || ""} onChange={(e) => updateEducation(idx, "graduationDate", e.target.value)} />
                    </label>
                  </div>
                </div>
              ))}
              {(!formData.education || formData.education.length === 0) && readOnly && (
                <div className="card" style={{ padding: 24, textAlign: "center", color: "var(--mut)" }}>No education has been added.</div>
              )}
            </div>
          </div>

          {/* Skills and languages */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              <label className="mut">Skills (comma separated)
                <textarea
                  className="in"
                  style={{ minHeight: 72, padding: 10 }}
                  disabled={readOnly}
                  value={Array.isArray(formData.skills) ? formData.skills.join(", ") : formData.skills}
                  onChange={(e) => update("skills", e.target.value.split(",").map((s) => s.trim()).filter(Boolean))}
                  placeholder="JavaScript, React, TypeScript"
                />
              </label>
              <label className="mut">Languages
                <textarea
                  className="in"
                  style={{ minHeight: 72, padding: 10 }}
                  disabled={readOnly}
                  value={formData.languages}
                  onChange={(e) => update("languages", e.target.value)}
                  placeholder="English (Native), Spanish (Conversational)"
                />
              </label>
            </div>
          </div>

          {/* Resume */}
          <div style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
            <h3 style={{ margin: "0 0 4px", fontSize: 16, fontWeight: 600 }}>Resume</h3>
            <div className="mut" style={{ marginBottom: 12 }}>
              Extract text from a text-based PDF, DOCX, or TXT resume in your browser. Name, contact details, summary, skills, work history, education, and languages are filled when recognizable. The assigned login email is preserved. Review imported details before saving; other fields stay unchanged.
            </div>
            <input
              className="in"
              type="file"
              accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
              disabled={readOnly || isIngestingResume}
              style={{ paddingTop: 8 }}
              onChange={(event) => {
                setResumeFile(event.target.files?.[0] || null);
                setSavedNotice("");
                setSaveError("");
              }}
            />
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 12 }}>
              <div className="mut" style={{ fontSize: 11 }}>{resumeFile?.name || "No file chosen"}</div>
              {!readOnly && (
                <button
                  type="button"
                  className="btn dark"
                  style={{ minHeight: 40 }}
                  disabled={!resumeFile || isIngestingResume}
                  onClick={handleResumeIngestion}
                >
                  <span style={{ marginRight: 8 }}>&#8593;</span>
                  {isIngestingResume ? "Ingesting..." : "Ingest resume"}
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Footer Save Action */}
      {!readOnly && (
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 12, marginTop: 12, borderTop: "1px solid var(--line)", paddingTop: 16 }}>
          {savedNotice && <span className="b g" style={{ alignSelf: "center" }}>{savedNotice}</span>}
          <button className="btn dark" type="button" onClick={handleSave}>
            {saveLabel}
          </button>
        </div>
      )}
    </div>
  );
}
