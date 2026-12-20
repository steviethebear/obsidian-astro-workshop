'use strict';

const { Plugin, Notice } = require('obsidian');
const { execFile } = require('child_process');
const path = require('path');

// Update this path to the local clone of your Astro site repo.
const REPO_DIR = '/absolute/path/to/obsidian-astro-workshop';
const PUBLISH_SCRIPT = path.join(REPO_DIR, 'publish.sh');

class WorkshopPublishPlugin extends Plugin {
  async onload() {
    this.isPublishing = false;

    this.addRibbonIcon('upload-cloud', 'Publish site', () => {
      this.runPublish();
    });

    this.addCommand({
      id: 'publish-site',
      name: 'Publish site',
      callback: () => {
        this.runPublish();
      },
    });
  }

  runPublish() {
    if (this.isPublishing) {
      new Notice('Site publish is already running…', 4000);
      return;
    }

    this.isPublishing = true;
    const progressNotice = new Notice('Publishing site (syncing, building, pushing)…', 0);

    const env = {
      ...process.env,
      PATH: `/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${process.env.PATH || ''}`,
    };

    execFile(
      '/bin/zsh',
      [PUBLISH_SCRIPT],
      {
        cwd: REPO_DIR,
        env,
        timeout: 180000,
        maxBuffer: 4 * 1024 * 1024,
      },
      (error, stdout, stderr) => {
        progressNotice.hide();
        this.isPublishing = false;

        if (stdout && stdout.trim()) {
          console.log('[obsidian-astro-publish] stdout:\n' + stdout);
        }
        if (stderr && stderr.trim()) {
          console.warn('[obsidian-astro-publish] stderr:\n' + stderr);
        }

        if (error) {
          const detail = (stderr || stdout || error.message || 'Unknown error').trim().split('\n').pop();
          console.error('[obsidian-astro-publish] failed:', error);
          new Notice(`Publish failed: ${detail}`, 10000);
          return;
        }

        const out = (stdout || '').trim();
        const lastLine = out ? out.split('\n').pop() : 'done';
        if (out.includes('no changes to publish')) {
          new Notice('Site is already up to date (no changes to publish).', 5000);
        } else {
          new Notice(`Published: ${lastLine}`, 7000);
        }
      }
    );
  }
}

module.exports = WorkshopPublishPlugin;
