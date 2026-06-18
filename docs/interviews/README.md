# Google Cloud Data Engineer — Interview Preparation Guide

> **Level**: Professional / Senior Data Engineer  
> **Platform**: Google Cloud Platform  
> **Format**: Mixed — technical, system design, behavioral, coding

---

## How to Use This Material

This repository is structured as a **progressive study path**. Each module builds on the previous one. Here's how to approach it:

1. **Start with fundamentals** — `01_gcp_fundamentals.md` and `02_data_engineering.md` cover the core knowledge you must have at your fingertips.
2. **Deepen into streaming** — `03_streaming.md` if the role mentions real-time processing (most senior roles do).
3. **Machine Learning** — `04_machine_learning.md` for roles requiring ML pipeline knowledge.
4. **System Design** — `05_system_design.md` is your most important module for senior roles. Practice sketching architectures.
5. **Behavioral** — `06_behavioral.md` using STAR. Prepare stories, not scripts.
6. **Certification** — `07_certification_prep.md` if you're pursuing the Google Cloud Professional Data Engineer cert.
7. **Coding** — `08_coding_challenges.md` for on-site coding rounds.
8. **Scenarios** — `09_scenarios.md` for troubleshooting and operational questions.

### Study Schedule

| Timeframe | Focus | Daily Commitment |
|-----------|-------|------------------|
| Week 1–2 | GCP Fundamentals + Data Engineering (files 1–2) | 2 hours |
| Week 3 | Streaming + Machine Learning (files 3–4) | 2 hours |
| Week 4–5 | System Design (file 5) — sketch 2 designs/day | 3 hours |
| Week 6 | Behavioral + Certification Prep (files 6–7) | 1.5 hours |
| Week 7 | Coding + Scenarios (files 8–9) | 2 hours |
| Week 8 | Full mock interviews, review weak areas | 3 hours |

---

## Common Interview Formats

### Phone / Video Screen (45–60 min)
- Brief introduction
- 2–3 technical questions (GCP services, data modeling)
- 1 lightweight system design question
- Q&A

### On-site / Virtual Loop (4–6 hours)
Broken into sessions:

| Round | Duration | Focus |
|-------|----------|-------|
| Technical Deep Dive | 60 min | GCP services, data engineering, streaming |
| System Design | 60 min | Architecture design on whiteboard / Miro |
| Coding | 45–60 min | Python, SQL, or both |
| Behavioral | 45–60 min | Leadership, conflict, ambiguity |
| Hiring Manager | 45 min | Experience deep-dive, culture fit |

---

## What to Expect by Company Type

### Startup (Seed–Series C)
- **Focus**: Speed, versatility, ownership
- **Questions**: "Build a pipeline that does X", practical GCP experience
- **Expect**: Generalist questions, less emphasis on theory
- **Advice**: Show you can own the full stack. Highlight past projects where you wore multiple hats.

### Mid-Size (Series D–Public)
- **Focus**: Scale, reliability, team collaboration
- **Questions**: Design for scale, tradeoff discussions, incident response
- **Expect**: More process-oriented questions, cross-team collaboration
- **Advice**: Demonstrate structured thinking. Talk about tradeoffs you made and why.

### FAANG / Big Tech
- **Focus**: Fundamentals, systems thinking, algorithms
- **Questions**: Heavy system design, distributed systems concepts, coding
- **Expect**: Bar-raising interviews with multiple interviewers, each evaluating a different axis
- **Advice**: Practice the "interview game." Know L4 vs L5 expectations. Study distributed systems patterns.

### Consulting / GCP Partner
- **Focus**: Client communication, solution architecture, migration
- **Questions**: How would you migrate X? How do you handle client requirements?
- **Expect**: More emphasis on communication and architectural decisions
- **Advice**: Prepare case studies of past engagements. Practice explaining technical decisions to non-technical stakeholders.

---

## Key Topics by Seniority Level

| Topic | Junior (0–2 yr) | Mid (2–5 yr) | Senior (5+ yr) |
|-------|-----------------|--------------|----------------|
| GCP Services | Know names & basics | Deep understanding | Tradeoffs & migration patterns |
| Data Modeling | Star schema, SCD | Advanced modeling, Data Vault | Architecture decisions at scale |
| Streaming | Basic Pub/Sub | Dataflow, windowing | End-to-end streaming architecture |
| System Design | Single-service design | Multi-service, tradeoffs | Global-scale, cost optimization |
| Leadership | Individual delivery | Mentoring juniors | Org-wide impact, architecture review |
| Coding | Simple pipelines | Complex transformations | Performance optimization |

---

## Recommended External Resources

- **Google Cloud Official Docs**: [cloud.google.com/docs](https://cloud.google.com/docs)
- **Professional Data Engineer Exam Guide**: [cloud.google.com/data-engineer](https://cloud.google.com/certification/data-engineer)
- **Dataflow Beam Programming Guide**: [beam.apache.org/documentation](https://beam.apache.org/documentation/)
- **Martin Kleppmann — Designing Data-Intensive Applications**: The definitive book on distributed data systems
- **Alex Xu — System Design Interview**: Great for system design patterns
- **Google Cloud Skills Boost**: Hands-on labs and quests
- **Coursera — Data Engineering on GCP**: Professional certificate program

---

## Before Each Interview

1. Review the job description and identify keywords
2. Pick 3 relevant system design scenarios from this guide
3. Prepare 3 STAR stories that match the role
4. Review the coding challenges — warm up with Python
5. Check your internet, camera, and quiet environment
6. Have Google Cloud Console ready to share screen if asked
