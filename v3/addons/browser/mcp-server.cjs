// Starts Playwright MCP exactly as its own cli.js does, minus one tool.
//
// `browser_run_code_unsafe` runs arbitrary JavaScript in this Node process
// (its own description: "RCE-equivalent"). Playwright MCP counts it as a core
// tool, which no command-line flag or config file switches off. An AI app
// that a web page talked into calling it could read or rewrite anything this
// process can reach, including the site-access policy the entrypoint writes,
// and could connect anywhere without going through the browser at all. So the
// add-on never offers it: the tool is taken out of the list Playwright MCP
// builds its tool set from, before the server starts.
//
// This uses the same internal module @playwright/mcp's cli.js and index.js
// load (`playwright-core/lib/coreBundle`). If an update renames or moves the
// tool, the server refuses to start instead of offering it, and the smoke
// test fails.
'use strict';

const WITHHELD = 'browser_run_code_unsafe';

const { program } = require('playwright-core/lib/utilsBundle');
const { tools } = require('playwright-core/lib/coreBundle');
const packageJSON = require('@playwright/mcp/package.json');

const list = tools.browserTools;
const index = Array.isArray(list) ? list.findIndex((tool) => tool.schema?.name === WITHHELD) : -1;
if (index < 0) {
  console.error(
    `[palaia-browser] Playwright MCP ${packageJSON.version} has no ${WITHHELD} tool where this ` +
      'launcher expects it; refusing to start rather than offer it. Check mcp-server.cjs ' +
      'against the new Playwright MCP version.',
  );
  process.exit(1);
}
list.splice(index, 1);
if (tools.filteredTools({ capabilities: ['vision', 'pdf', 'devtools'] }).some((t) => t.schema.name === WITHHELD)) {
  console.error(`[palaia-browser] ${WITHHELD} is still offered; refusing to start.`);
  process.exit(1);
}

const command = program.version('Version ' + packageJSON.version).name('Playwright MCP');
tools.decorateMCPCommand(command, packageJSON.version);
void program.parseAsync(process.argv);
