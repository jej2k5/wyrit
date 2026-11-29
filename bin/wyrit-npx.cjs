#!/usr/bin/env node
'use strict';

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const { version } = require('../package.json');

const repository = 'https://github.com/jej2k5/wyrit';
const uvInstallHelp = 'https://docs.astral.sh/uv/getting-started/installation/';
const windows = process.platform === 'win32';

function executable(name, directories) {
  for (const directory of directories) {
    const candidate = path.resolve(directory, windows ? name + '.exe' : name);
    try {
      if (fs.statSync(candidate).isFile()) {
        fs.accessSync(candidate, fs.constants.X_OK);
        return candidate;
      }
    } catch (error) {
      if (!['ENOENT', 'ENOTDIR', 'EACCES', 'EPERM'].includes(error.code)) throw error;
    }
  }
}

const pathDirectories = (process.env.PATH || '').split(path.delimiter).filter(Boolean);

function findUv() {
  const { UV_UNMANAGED_INSTALL, UV_INSTALL_DIR, XDG_BIN_HOME, XDG_DATA_HOME, CARGO_HOME } =
    process.env;
  const home = os.homedir();
  return executable('uv', [
    ...pathDirectories,
    UV_UNMANAGED_INSTALL,
    UV_INSTALL_DIR,
    XDG_BIN_HOME,
    XDG_DATA_HOME && path.resolve(XDG_DATA_HOME, '..', 'bin'),
    path.join(home, '.local', 'bin'),
    path.join(CARGO_HOME || path.join(home, '.cargo'), 'bin'),
  ].filter(Boolean));
}

function confirmInstall() {
  const prompt = readline.createInterface({ input: process.stdin, output: process.stdout });
  return new Promise(resolve => {
    prompt.once('close', () => resolve(false));
    prompt.question('Install uv now? [y/N] ', answer => {
      resolve(/^y(es)?$/i.test(answer.trim()));
      prompt.close();
    });
  });
}

async function installUv(yes) {
  const script = windows
    ? 'irm https://astral.sh/uv/install.ps1 | iex'
    : 'curl -LsSf https://astral.sh/uv/install.sh | sh';
  const command = windows ? 'powershell.exe' : '/bin/bash';
  const args = windows ? ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command']
    : ['-o', 'pipefail', '-c'];
  console.log('uv installs Python command-line tools in isolated environments.');
  console.log(`${command} ${args.join(' ')} "${script}"`);
  if (!yes && !(await confirmInstall())) {
    console.log(`Install uv manually and run the Wyrit installer again. ${uvInstallHelp}`);
    return;
  }
  const install = spawnSync(command, [...args, script], { stdio: 'inherit' });
  const uv = install.status === 0 && findUv();
  if (!uv) throw new Error(`Could not install uv. Install it manually and try again. ${uvInstallHelp}`);
  return uv;
}

function parseArgs(args) {
  let ref;
  const setupArgs = [];
  for (let index = 0; index < args.length; index++) {
    const arg = args[index];
    if (arg === '--ref' || arg.startsWith('--ref=')) {
      ref = arg === '--ref' ? args[++index] : arg.slice('--ref='.length);
      if (!ref || ref.startsWith('-') || /[\s#?%]/.test(ref)) {
        throw new Error('Pass a branch, tag, or commit with --ref.');
      }
    } else {
      setupArgs.push(arg);
    }
  }
  return { ref, setupArgs };
}

function defaultRef(git) {
  const tag = `v${version}`;
  const lookup = spawnSync(git, ['ls-remote', '--exit-code', '--tags', repository, `refs/tags/${tag}`],
    { stdio: ['ignore', 'ignore', 'inherit'] });
  if (lookup.status === 0) return tag;
  if (lookup.status === 2) return 'main';
  throw new Error('Could not check GitHub for the Wyrit release tag. Check the connection or pass --ref.');
}

async function main() {
  const git = executable('git', pathDirectories);
  if (!git || spawnSync(git, ['--version'], { stdio: 'ignore' }).status !== 0) {
    throw new Error('Git is required. Install it from https://git-scm.com/downloads, add it to PATH, and try again.');
  }
  const { ref, setupArgs } = parseArgs(process.argv.slice(2));
  const uv = findUv() || await installUv(setupArgs.includes('--yes'));
  if (!uv) return 1;

  const selected = ref || defaultRef(git);
  console.log(`Installing Wyrit from ${selected}.`);
  const install = spawnSync(uv, ['tool', 'install', '--reinstall-package', 'wyrit',
    `git+${repository}@${selected}`], { stdio: 'inherit' });
  if (install.status !== 0) throw new Error('Could not install Wyrit with uv. Check the output above.');

  const bin = spawnSync(uv, ['tool', 'dir', '--bin'], { encoding: 'utf8' });
  const directory = bin.stdout?.trim();
  const wyrit = bin.status === 0 && directory && executable('wyrit', [directory]);
  if (!wyrit) throw new Error('Could not find the installed wyrit command. Run uv tool dir --bin to check its location.');

  // npx puts its own wyrit shim on PATH. Always run the launcher from uv.
  if (!pathDirectories.some(entry => path.resolve(entry) === path.dirname(wyrit))) {
    console.log(`Add ${directory} to PATH to run wyrit from your terminal. Run uv tool update-shell or add it manually, then open a new terminal.`);
  }
  const setup = spawnSync(wyrit, ['setup', ...setupArgs], { stdio: 'inherit' });
  if (setup.error) throw new Error('Could not start the installed wyrit command.');
  return setup.status ?? 1;
}

main().then(status => {
  process.exitCode = status;
}).catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
