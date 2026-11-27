```
   ___   _____ _____ _____ _____      ___   _____ _____ _   _ _____
  / _ \ /  ___/  __ \_   _|_   _|    / _ \ |  __ \  ___| \ | |_   _|
 / /_\ \\ `--.| /  \/ | |   | |     / /_\ \| |  \/ |__ |  \| | | |
 |  _  | `--. \ |     | |   | |     |  _  || | __|  __|| . ` | | |
 | | | |/\__/ / \__/\_| |_ _| |_    | | | || |_\ \ |___| |\  | | |
 \_| |_/\____/ \____/\___/ \___/    \_| |_/ \____|____/\_| \_/ \_/
```

A personal AI agent with a website built entirely from ASCII. That includes the background, the cursor, and the interface.

You give it a task. It researches and writes code until the task is done, and you watch it work in a terminal-style console.

Built in public.

## What it is

- **Public landing page.** An ASCII "frontier lab" home page that introduces the project.
- **Private console.** A login-protected terminal UI where I send the agent tasks, watch progress live, and browse past tasks and results.
- **Long-running agent.** Tasks run on the server and keep going after the browser tab closes.

## ASCII style

The site combines two rendering approaches:

- **Grid UI.** Real HTML in a monospace font on a fixed character grid, with box-drawing panels (`┌─┐ │ └─┘`). Inputs, text selection, and screen readers keep working.
- **Canvas scenes.** Full-screen character canvases for the background, the hero, and transitions, plus an ASCII cursor that replaces the mouse pointer.

## Roadmap

- [ ] Phase 0: plan the stack and agent design
- [ ] Phase 1: ASCII design system (grid, panels, cursor, background)
- [ ] Phase 2: public landing page
- [ ] Phase 3: private console with auth
- [ ] Phase 4: long-running agent with live progress and task history
- [ ] Phase 5: iMessage access through a relay

## Status

Planning. No code yet.

## License

[MIT](LICENSE)
