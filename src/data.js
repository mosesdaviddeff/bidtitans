// Sample data. Replace with API calls to your backend (FastAPI + PostgreSQL).
export const bidders = [
  { id: "b1", name: "Amina K.", email: "amina@example.com", titles: "Frontend Engineer, React Developer", minSalary: 60000, location: "Remote", skills: "React, TypeScript, Next.js, Figma" },
  { id: "b2", name: "Daniel O.", email: "daniel@example.com", titles: "Flutter Developer, Mobile Engineer", minSalary: 55000, location: "Remote", skills: "Flutter, Dart, Firebase" },
];
export const jobs = [
  { id: 1, title: "Senior React Developer", company: "Northwind Labs", salary: "USD 85k to 100k", skills: ["React", "TypeScript", "GraphQL"], source: "LinkedIn", url: "#", assignedTo: "b1", status: "not_applied", proof: null },
  { id: 2, title: "Frontend Engineer", company: "Brightpath Health", salary: "USD 70k to 90k", skills: ["React", "Next.js"], source: "Indeed", url: "#", assignedTo: "b1", status: "applied", proof: { name: "proof_0412.png", state: "pending" } },
  { id: 3, title: "Flutter Mobile Developer", company: "Kora Payments", salary: "USD 60k to 75k", skills: ["Flutter", "Dart"], source: "Wellfound", url: "#", assignedTo: "b2", status: "not_applied", proof: null },
  { id: 4, title: "Product Designer", company: "Lumen Studio", salary: "Not listed", skills: ["Figma"], source: "LinkedIn", url: "#", assignedTo: null, status: "not_applied", proof: null },
];
