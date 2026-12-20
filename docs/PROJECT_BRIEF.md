# Dunsparce

*A composable agent harness for autonomous gameplay*

**Project proposal / For collaborator review**

## Project vision

### What are we building?

Imagine starting Pokémon Red, handing the controller to an AI, and watching it figure out how to beat the game. Dunsparce would connect agents to an emulator, let them observe and act, and record how well they perform.

Rather than building a single Pokémon bot around Claude or GPT, we want a reusable framework for autonomous gameplay and long-horizon decision-making. Pokémon is our starting point, not a dependency of the core harness. We should be able to swap models, games, tools and knowledge without rewriting unrelated code.

### Why Pokémon?

Pokémon is a fun but surprisingly rich test environment. Beating it requires exploration, navigation, combat, resource management, memory and planning over thousands of decisions. Progress is measurable without another AI judging it.

### What we want to learn

- How much does model capability matter compared with the quality of the harness?
- How do memory, knowledge and procedural skills affect long-horizon performance?
- How much information about the game and assistance with actions does an agent need?
- Can smaller or self-hosted models compete with expensive commercial models?
- Can agents, tools and skills transfer between games?

### What success looks like

Our proposed first milestone is an agent defeating Brock without human gameplay intervention. The longer-term goal is a complete autonomous playthrough, with enough instrumentation to explain what worked, what failed and how much it cost.

We want to design for multiple games and agent architectures, but implement only one of each initially. The rest of this brief outlines the proposed direction for discussion.

## How the Lego blocks fit together

At each decision point, the agent observes the game, chooses an action, and receives the resulting game state. The emulator can pause during inference. The intent is for each part of that loop to be independently replaceable.

| Building block | Responsibility and examples |
| --- | --- |
| Core harness | Execution, configuration, budgets, checkpoints, evaluation and telemetry. |
| Agent and inference | Decision-making through Claude, GPT, JEV, local learned policies or hybrids; commercial, self-hosted or in-process inference. |
| Emulator adapter | Controller inputs, frame advancement, screenshots, memory and save states (e.g. PyBoy or mGBA). |
| Game adapter | Interprets game-specific state, mechanics and milestones (e.g. Red or Emerald). |
| Observation and action adapters | Screenshots or structured state; raw inputs, sequences or higher-level tools. |
| Memory and evaluation | Stores run discoveries and measures progress, autonomy and compute. |

### Game-agnostic core, Pokémon-first development

The core should know how to run an experiment and record a progression metric, but it should not need to know what a gym badge is. Pokémon-specific code belongs in game adapters, tools and evaluators; mechanics and guidance belong in associated resources. Reusable components should remain game-independent.

Adding Crystal should reuse PyBoy while introducing the necessary game-specific logic. Adding Emerald should add compatible game and emulator adapters, not rewrite the agent loop. A future non-Pokémon game using screenshots and controller inputs might need little more than a compatible emulator, goal and relevant resources; structured state and high-level tools would require game-specific code.

### Keep the interfaces practical

Use explicit capabilities and compatibility checks between blocks. Avoid forcing every game’s mechanics into one universal schema, or making the core assume that agents use text, chat history or tool calls.

## What agents can do and what they know

A component should be able to provide more than executable functionality. It can also expose the knowledge and skills relevant to its role, so the agent receives context appropriate to the experiment it is running.

| Component | Example associated resources |
| --- | --- |
| Pokémon Red | Generation I mechanics, matchup information and game-specific progression guidance. |
| Pokémon Emerald | Generation III mechanics, abilities and double-battle guidance. |
| Navigation tool | Instructions for finding and reaching a destination using available actions. |
| Observation adapter | Schema explaining available state and how to interpret it. |
| Memory system | Instructions for retrieving and storing useful discoveries. |

Markdown and skill files are a natural format for LLM agents. Other decision models may need structured tables, executable policies or learned representations instead. The harness should discover compatible resources and make them available without assuming how a model consumes them. Give agents a concise description of available resources and retrieve details when needed, rather than including every document in every prompt.

### Assistance is an experimental variable

An agent might receive only screenshots and controller information, or also structured state (party health, inventory, coordinates), high-level tools, mechanics, procedural skills, strategy, or a walkthrough. These are separate choices: we should track what the harness provides and distinguish human-observable information from privileged game state.

This lets us compare the effect of model capability, action abstraction and prior knowledge. A weaker model with relevant skills might outperform a stronger one without them. Skills may also transfer between games.

### Memory and reliability

Keep static component knowledge separate from what the agent learns during play: explored maps, NPC hints, current objectives and failed attempts. Detect repeated actions, handle inference failures, enforce budgets and resume interrupted runs from checkpoints. Assistance should not silently turn into human intervention or automated gameplay.

### Keep it lightweight

Initially, a few local resource files and a simple registry may be enough. We do not need a generalized plugin platform or a sophisticated retrieval system before the first gym.

## Getting started together

### Proposed development sequence

- Connect Pokémon Red and PyBoy; define minimal observation, action and save-state interfaces.
- Run a baseline and one API-backed agent. Record traces, progression, costs and the resources it receives.
- Attempt the first gym under a fixed budget; improve tools, skills or memory based on failures.
- Add self-hosted inference and alternative configurations; work toward full-game runs and additional games.

### How we would compare runs

Track badges, milestones, completion rate, blackouts, repeated actions, human interventions and wall-clock time. For APIs, track token usage and actual cost; for local models, track latency, GPU time and memory. Use comparable starting states and repeat trials where practical.

### What might it cost?

For illustration, 5,000 calls with 2,000 input and 200 output tokens each would consume 10 million input and 1 million output tokens. At hypothetical rates of $2 and $10 per million, respectively, that is $30 before caching or additional reasoning. Actual costs are unmeasured and could be much higher. A proposed $10–20 cap per early experiment would help us learn; self-hosting has hardware and compute costs instead.

### Likely starting stack

Python, PyBoy and local execution. Gymnasium-inspired interfaces, LiteLLM, PyTorch, SQLite and self-hosted inference servers are candidates, not commitments. JEV’s specific integration contract needs clarification. Additional emulators, a dashboard and distributed infrastructure are not MVP requirements.

### Questions for the three of us

- Do we agree on a game-agnostic core and Pokémon-first scope? Which boundaries are essential now?
- What observations, actions, knowledge and skills should our first agent have?
- Which models, hardware, budgets and first milestone should we prioritize?
- Which workstreams interest each of us: environment integration, agents and resources, or evaluation and tooling?

Next step: agree on the first milestone, constraints and ownership, then turn those decisions into a technical design. Use legally obtained ROMs and do not redistribute them with the project.
