# K-01 — J.A.R.V.I.S.-inspired capability specification

Updated: 2026-12-21

## 1. Product target

K-01 is intended to become a personal, proactive, multimodal operating assistant inspired by the fictional J.A.R.V.I.S. from the Marvel Cinematic Universe. The reference is a capability benchmark, not a promise that fictional physics or unrestricted autonomy can be reproduced.

The target is not a voice chatbot with a character skin. It is one persistent assistant intelligence connected to memory, planning, tools, devices, sensors, visual interfaces and a permission system. Different clients (iPhone, desktop, home station and avatar) are interfaces to the same K-01 identity and authorized data.

## 2. Capability model derived from the films

The following groups summarize recurring on-screen roles of J.A.R.V.I.S.:

1. Conversational partner: natural voice interaction, context awareness, concise reporting, recommendations, disagreement and continuity.
2. Personal and household operating system: control of connected building systems, lighting, climate, entertainment, access status and routines.
3. Information and research assistant: retrieve information, synthesize evidence, explain uncertainty and surface relevant context.
4. Engineering and creative co-pilot: help design, model, code, test, troubleshoot and iterate on complex projects.
5. Situational awareness: combine authorized sensor and system data, detect anomalies, summarize what changed and suggest safe responses.
6. Device and interface orchestration: move work between screens and devices, present contextual visualizations, and coordinate multiple connected tools.
7. Operational assistant: manage schedules, tasks, communications drafts, projects, resources and status reporting.
8. Resilience and security: protect access, preserve data, detect suspicious activity, maintain logs and recover from failures.

Film-only capabilities such as sentient consciousness, impossible holograms, superhuman omniscience, instantaneous universal hacking, autonomous weapons, arc-reactor technology and unrestricted global surveillance are not implementation requirements. K-01 must not control weapons or perform harmful surveillance.

## 3. K-01 target architecture

### A. Core intelligence and orchestration
- Model gateway with interchangeable providers and local-model options where practical.
- Intent router that selects conversation, research, coding, planning or device-control workflows.
- Agent orchestrator for multi-step tasks, checkpoints, retries, deadlines and handoffs.
- Tool registry with explicit schemas, scopes and per-tool permissions.
- Context assembler that retrieves only the memory and files relevant to the current task.

### B. Persistent memory and knowledge
- Personal profiles and explicitly shared household memory.
- Facts, preferences, events, conversations, projects, tasks, decisions and procedures.
- Source, timestamp, owner, confidence, privacy class, expiry and revision history for memory items.
- Search by exact terms and semantic meaning.
- Approval workflow for sensitive or uncertain memories.
- Encryption, backups, export, restore and audit history.
- No silent merging of Sergio's private data with Yulia's profile.

### C. Proactive executive agent
- Scheduler, event queue and background worker.
- Morning briefing, calendar preparation, reminders and follow-up tracking.
- Monitors only user-approved tasks, deadlines and conditions.
- Prioritizes by urgency, importance and user-defined quiet hours.
- Can prepare work independently and notify the user; actions with external consequences require approval according to risk.
- Every autonomous action has an owner, reason, timestamp, outcome and audit record.

### D. Voice and identity
- Speech-to-text, turn-taking, interruption handling and streaming text-to-speech.
- Wake phrase or explicit activation on supported devices.
- Speaker recognition as a convenience signal, never as sole authentication for sensitive actions.
- Consistent voice, personality and conversational state across clients.
- Push-to-talk and clear microphone/camera status controls.
- iOS background and notification behavior must respect platform restrictions.

### E. Computer and work agent
- Authorized browser and desktop interaction.
- GitHub repository work, code changes, tests, CI inspection and documentation.
- Document, spreadsheet, presentation, image and website workflows.
- Research with citations and source comparison.
- Customer workflow support: brief, proposal, design, implementation, testing, delivery and maintenance.
- Staged execution with previews and approval before publishing, sending or spending.

### F. Home and environment
- A local home hub, preferably based on interoperable platforms such as Home Assistant and supported standards.
- Lighting, climate, media and compatible appliance control.
- Presence and environmental sensors only with explicit consent and visible controls.
- Safe device state checks, timeouts, manual override and fail-safe behavior.
- Heating appliances, locks and other safety-critical devices require stricter policies; no blind or repeated activation.
- Local control should continue for essential household routines if cloud connectivity fails.

### G. Visual interface and avatar
- K-01 3D avatar based on the saved canonical design.
- Lip sync, eye direction, facial expressions, gestures and state-aware animation.
- Desktop/mobile dashboard with tasks, memory, device states, notifications and active workflows.
- Screen or projector presentation as the practical first spatial interface.
- True free-floating holography is experimental and not a baseline commitment.

### H. Security, privacy and reliability
- Individual accounts, role-based access and explicit shared spaces.
- Least-privilege tool credentials and secret storage outside source control.
- Confirmation gates for money, purchases, external messages, publication, account changes, private-data disclosure and safety-critical devices.
- Read-only mode by default for new integrations.
- Audit log, rate limits, anomaly alerts, backup verification and recovery drills.
- Human override and emergency stop for device automation.
- No self-modifying production code or privilege escalation without review.

## 4. Autonomy levels

- Level 0 — Observe: answer, summarize and explain; no external changes.
- Level 1 — Prepare: draft plans, code, messages and actions for review.
- Level 2 — Execute reversible low-risk actions: organize approved files, update task state, run tests and perform explicitly authorized routine actions.
- Level 3 — Execute consequential actions after confirmation: send messages, publish, purchase, change account settings or operate safety-relevant devices.
- Level 4 — Limited delegated operation: only narrow, pre-approved workflows with budgets, scopes, time limits, monitoring and a stop mechanism.

No blanket permission for unrestricted autonomy. Permission is scoped by tool, data, person, device, action and risk.

## 5. Feasibility assessment

### Buildable with current technology
- Natural voice conversation and persistent context.
- Structured memory, profiles, search and approvals.
- Proactive reminders and scheduled briefings.
- Research, coding, GitHub operations and document creation.
- Browser/desktop agents for supported workflows.
- Smart-home orchestration through supported hubs.
- 3D avatar with real-time speech animation.
- Cross-device synchronization through a secure backend.

### Buildable with substantial integration work
- Reliable long-running agent workflows with recovery.
- Robust speaker identification in noisy environments.
- A home voice station with wake-word processing and local fallback.
- Rich situational awareness from multiple authorized sensors.
- Seamless handoff between iPhone, desktop and home display.
- Useful projector-based spatial interface.

### Experimental, constrained or fictional
- A free-floating visible hologram without a physical display medium.
- Human-level general intelligence or consciousness.
- Perfect memory, perfect speech recognition or guaranteed correct autonomous decisions.
- Universal access to every device, website or private system.
- Instant analysis of any unknown technology.
- Unlimited independent action without supervision or platform restrictions.

## 6. Implementation roadmap

Priority is to build the central system before adding spectacle. A beautiful avatar connected to unreliable memory and no tools would be a screensaver, not J.A.R.V.I.S.

### Phase 1 — Reliable core
- Finish SQLite Memory Engine integration into the API.
- Add profile-aware authorization; keep Sergio and Yulia private data separated.
- Add memory suggestions, approvals, version history, export and restore tests.
- Add provider adapter, structured tool registry and audit log.
- Keep the existing monthly project ceiling at 5,000 RUB unless the user explicitly approves a change.

### Phase 2 — Voice-first K-01
- Build a streaming voice pipeline with interruption support.
- Add persistent session context and safe wake/activation flow.
- Build an iPhone client and Shortcuts/Siri handoff within iOS limits.
- Add clear privacy and microphone controls.

### Phase 3 — Proactive agent
- Add scheduler, event queue and worker.
- Implement morning briefing, reminders, deadlines and follow-ups.
- Add autonomy levels and approval inbox.
- Add failure recovery and action history.

### Phase 4 — Workbench and earning engine
- Connect authorized browser, files and GitHub tools.
- Build repeatable website, design, automation and software delivery workflows.
- Add project tracking, client pipeline, time/cost accounting and quality gates.
- Keep the user's goal of earning the first million RUB as a tracked business objective, not a promised result.

### Phase 5 — Avatar and spatial interface
- Create a rigged 3D K-01 model from the canonical reference.
- Implement lip sync, expressions, gaze and gestures.
- Build a desktop/home dashboard, then projector mode.
- Test hardware and recurring costs before purchasing equipment.

### Phase 6 — Home integration
- Deploy a local home hub.
- Start with low-risk lighting and media.
- Add climate and appliance integrations only after state verification and fail-safe tests.
- Add separate user permissions and shared household routines.

### Phase 7 — Advanced orchestration
- Coordinate multiple agents and devices.
- Add multimodal sensor summaries, anomaly detection and offline fallbacks.
- Increase autonomy only after measured reliability, logs, limits and recovery tests.

## 7. Immediate engineering priorities

1. Complete SQLite Memory Engine API integration without deleting or silently migrating the legacy JSON store.
2. Enforce server-side profile identity; do not accept arbitrary profile IDs from clients.
3. Add a task/event model and a minimal scheduler only after durable memory and authorization are in place.
4. Design the tool registry and action audit model before connecting broad computer-control permissions.
5. Prototype voice as the first user-facing interface; keep avatar work early but do not let it block core reliability.
6. Update this document and the master roadmap after each verified implementation increment.

## 8. Definition of success

K-01 is progressing toward the J.A.R.V.I.S. benchmark when it can reliably:
- remember approved context and retrieve it with provenance;
- understand voice requests and maintain a coherent session;
- plan and complete multi-step tasks using authorized tools;
- initiate useful reminders and briefings at appropriate times;
- operate connected devices safely;
- present itself through a consistent animated avatar;
- recover from failures and explain what it did;
- protect each person's private data and request approval when required.

The benchmark is dependable usefulness and safe initiative, not theatrical claims of sentience or unlimited power.

## 9. Reference basis

- Marvel / D23, "MCU Robot Roundup": J.A.R.V.I.S. manages Stark's buildings and supports Stark Industries and the Avengers: https://d23.com/mcu-robot-roundup/
- Marvel Entertainment, "JARVIS - Iron Man 3 Second Screen Experience": voice interaction and companion interface concept: https://www.youtube.com/watch?v=6i5hho2aD-E
- Iron Man screenplay (2007): examples of J.A.R.V.I.S. scanning, analysis and design assistance: https://www.screenwritersnetwork.co.uk/wp-content/uploads/2021/03/Iron-Man-Script.pdf
- University of North Carolina at Greensboro dissertation, analysis of J.A.R.V.I.S. interfaces and augmented design workflows: https://libres.uncg.edu/ir/uncg/f/Skelley_uncg_0154D_11922.pdf
- Imperial College London, "The Future of AI-mediated digital interactions", summary of J.A.R.V.I.S. as integrated assistant: https://www.imperial.ac.uk/media/imperial-college/staff/education-development-unit/public/AI-Enhanced-Storytelling-24-mars-%281%29-%281%29.pdf

This document describes a target architecture. A capability is not considered implemented until code, tests, operational configuration and documentation verify it.
