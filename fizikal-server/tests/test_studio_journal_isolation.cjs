const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function harness() {
  const source = fs.readFileSync(path.join(__dirname, '../frontend/app.js'), 'utf8');
  const state = {selectedStudioId: 101, journalData: {entries: ['old']}, journalFocus: 'old'};
  const host = {textContent: 'old rows'};
  const pending = [];
  let rendered = 0;
  const context = {state, $: () => host,
    api: () => new Promise((resolve, reject) => pending.push({resolve, reject})),
    populateJournalFilters: () => {}, renderJournal: () => {rendered++;}};
  vm.runInNewContext(source.slice(source.indexOf('function clearStudioJournal('),
    source.indexOf('function populateJournalFilters()')), context);
  return {context, state, host, pending, rendered: () => rendered};
}

test('switching clubs clears journal rows immediately and late responses cannot restore them', async () => {
  const h = harness();
  const first = h.context.loadJournal();
  assert.equal(h.state.journalData, null);
  assert.equal(h.host.textContent, 'טוען…');
  h.context.clearStudioJournal();
  h.state.selectedStudioId = 202;
  const second = h.context.loadJournal();
  h.pending[1].resolve({entries: ['club 202']}); await second;
  h.pending[0].resolve({entries: ['club 101 private notes']}); await first;
  assert.deepEqual(h.state.journalData.entries, ['club 202']);
  assert.equal(h.rendered(), 1);
});

test('an old failed request cannot overwrite a newly loaded club', async () => {
  const h = harness();
  const first = h.context.loadJournal();
  h.state.selectedStudioId = 202;
  const second = h.context.loadJournal();
  h.pending[1].resolve({entries: []}); await second;
  h.host.textContent = 'new journal';
  h.pending[0].reject(new Error('old failure')); await first;
  assert.equal(h.host.textContent, 'new journal');
  assert.equal(h.rendered(), 1);
});
