# Dunsparce — MVP context

Read this alongside the project's existing `PROJECT_BRIEF.md`. The brief defines the long-term vision; this document proposes a deliberately narrow first implementation. Neither is a finalized technical specification. Inspect the repository and respect existing conventions before proposing changes.

## Objective

Build a working vertical slice of Dunsparce: a composable, game-agnostic agent harness that can run an autonomous agent against a real emulator, record its decisions, and stop cleanly within a configurable budget.

Start with Pokémon Red and PyBoy to minimize emulator integration complexity. Defeating Brock from a fresh game without human gameplay intervention is the first meaningful research milestone, not a prerequisite for demonstrating that the MVP infrastructure works. A short, bounded run and a repeatable checkpoint-based scenario should be sufficient to validate the first implementation.

## Architectural boundaries

Keep the core independent of Pokémon mechanics, emulator details, language-model message formats, and provider-specific SDKs. Prefer straightforward Python interfaces and composition over elaborate plugin machinery.

| Building block | Responsibility |
| --- | --- |
| Core runner | Assemble compatible components; manage execution, lifecycle, limits, events and run artifacts. |
| Emulator adapter | Advance frames, send controller inputs, capture screenshots, read memory and manage save states. |
| Game adapter | Interpret game-specific state and measurable progression; isolate ROM/version-specific assumptions. |
| Observation adapter | Expose the configured subset of environment information to the agent. |
| Action adapter | Validate and translate permitted agent actions into environment interactions. |
| Agent | Decide what to do; own model-specific reasoning, context construction and working state. |
| Model/inference integration | Access API-backed, self-hosted or local models without coupling the environment to a provider. |
| Resources and memory | Make compatible, component-associated knowledge and skills available; keep static resources separate from run-specific discoveries. |
| Scenario and evaluation | Specify start state, objective and limits; independently measure outcomes rather than trusting the agent's claims. |

These are logical boundaries, not a mandate for nine separate packages or abstraction hierarchies. Some can initially be simple types, functions or local files. Define future extension points only where they serve the first vertical slice or prevent obvious coupling.

## Proposed MVP scope

- Local Python application with a CLI and a readable experiment configuration.
- One supported game/emulator combination (Pokémon Red and PyBoy), using a user-supplied ROM. Do not distribute ROMs or require real ROMs for ordinary automated tests.
- A baseline scripted or random agent and one API-backed agent, sharing the same environment contract. Choose the initial provider based on the available setup.
- A screenshot-based observation and a small controller-action interface, allowing bounded action sequences if useful. Add minimal structured state only where it materially improves the experiment or evaluation. Explicitly distinguish agent-visible data from evaluator-only state.
- A bounded working context and a minimal mechanism for loading relevant local Markdown knowledge/skills. Use resources appropriate to the active game, initially Pokémon Red and Generation I. The selected resources and their versions should be recorded. Avoid inserting every document into every request.
- Run tracing: configuration, model identity, actions, observations or artifact references, progress, errors, elapsed time, and token/cost data where available.
- Configurable step, time and spend limits; validate actions, handle inference failures, and terminate predictably. Do not assume unavailable usage data is zero.
- An emulator checkpoint or save-state workflow and a small scenario with independently verifiable progress.
- Tests using fakes/stubs for emulator and inference; a documented opt-in real-ROM and live-model smoke test.

## Engineering acceptance criteria

1. A developer can install the project, configure a ROM and inference credentials, and run the CLI using documented commands.
2. A baseline agent can complete a bounded observation-action loop without a paid API.
3. An API-backed agent can use the same loop, execute valid actions, and produce inspectable run artifacts without requiring human gameplay input.
4. Invalid actions, missing configuration and reached budgets have explicit, tested outcomes. Secrets and ROMs are excluded from version control; tests do not incur API costs by default.
5. A run records its initial conditions and configured assistance. A save-state scenario is repeatable where the emulator permits it; do not promise identical outcomes from stochastic model calls.
6. A hypothetical second game, emulator or agent can be added through compatible components without rewriting unrelated core code. Validate this with a lightweight fake or alternate component, not a second full game.
7. Builds/tests pass, and the README explains how to execute a short smoke test and pursue the Brock milestone. Report unexecuted live tests honestly.

## Preferred next expansion

Pokémon FireRed is the preferred next major game after the initial Pokémon Red harness is working. It provides a practical test of modularity: introduce a GBA emulator adapter (mGBA is a candidate, subject to validating programmatic integration), FireRed-specific game logic and Generation III resources without substantially changing the core runner or unrelated agents.

Completing Pokémon Red is not required before beginning this expansion. Prioritize a functional, reproducible initial experiment; then reassess the order of subsequent games. Pokémon Crystal is an optional intermediate test of swapping game adapters while retaining PyBoy.

## Explicitly defer

Multiple real games/emulators; multiple production inference adapters; advanced pathfinding or battle strategies; full-game completion guarantees; JEV-specific integration until its contract is understood; training/RL infrastructure; vector databases; sophisticated skill retrieval; distributed execution; web UI; and a custom software factory.

Preserve the option to support self-hosted and in-process models, but do not require all of them to work in the first slice. Gymnasium, LiteLLM, PyTorch, Pydantic and SQLite are candidates, not required dependencies. Prefer existing maintained primitives where justified.

## Decisions to resolve during design

- Exact initial observation/action representation, emulator stepping semantics, and decision boundary.
- Minimum model adapter contract, including support for non-language-model agents; what is owned by the agent vs. the runner.
- How to assemble components, declare capabilities and attach resources without excessive abstraction.
- How to define a quick initial scenario, detect progress, enforce budgets and capture reproducible traces.
- What is truly needed before the first real agent run vs. what should be deferred.

Record consequential decisions and alternatives in the design. State assumptions; ask for clarification only when a decision materially changes scope or blocks progress. The implementation plan should break work into testable increments with dependencies, verification commands and clear completion criteria.
