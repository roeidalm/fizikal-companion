async (page) => {
  // Run through the browser tool against the local synthetic server only.
  const assert = (condition, message) => { if (!condition) throw Error(message); };
  const errors = [];
  const onError = e => errors.push(e.message);
  page.on('pageerror', onError);
  const selectClub = async id => {
    const response = page.waitForResponse(r => r.url().endsWith('/api/studios/select') && r.request().method() === 'POST');
    await page.getByRole('combobox', {name: 'סטודיו נבחר'}).selectOption(String(id));
    assert((await response).ok(), 'Club switch failed');
    await page.waitForFunction(() => !document.querySelector('main').inert);
  };
  const cancel = async button => {
    await button.click();
    await page.locator('#reasonCode').selectOption('work');
    const response = page.waitForResponse(r => r.url().endsWith('/api/cancel') && r.request().method() === 'POST');
    await page.locator('#reasonConfirm').click();
    assert((await response).ok(), 'Cancellation failed');
  };
  try {
    await page.goto('http://127.0.0.1:8188/schedule?mode=week');
    if (await page.getByRole('button', {name: 'הבנתי', exact: true}).isVisible()) {
      await page.getByRole('button', {name: 'הבנתי', exact: true}).click();
    }
    await page.getByRole('combobox', {name: 'סטודיו נבחר'}).waitFor();
    await page.evaluate(() => {
      window.__parityConfirm = window.confirm;
      window.__parityConfirmations = [];
      window.confirm = message => { window.__parityConfirmations.push(String(message)); return true; };
    });
    await page.getByRole('button', {name: 'שלי', exact: true}).click();
    await page.locator('#view-mine .mine-item').first().waitFor();
    const previous = page.locator('#view-mine .mine-item').filter({hasText: 'יוגה'});
    if (await previous.count()) {
      await cancel(previous.getByRole('button', {name: 'ביטול הרשמה', exact: true}));
      await previous.waitFor({state: 'detached'});
    }
    await page.getByRole('button', {name: 'לוח', exact: true}).click();
    await page.locator('.schedule-sync summary').click();
    const refreshed = page.waitForResponse(r => r.url().endsWith('/api/refresh') && r.request().method() === 'POST');
    await page.locator('#refreshBtn').click();
    assert((await refreshed).ok(), 'Local sync failed');
    const yoga = page.locator('.session').filter({has: page.locator('.cat', {hasText: 'יוגה'})})
      .filter({has: page.getByRole('button', {name: 'הזמן', exact: true})}).first();
    await yoga.waitFor();
    const booked = page.waitForResponse(r => r.url().endsWith('/api/book') && r.request().method() === 'POST');
    await yoga.getByRole('button', {name: 'הזמן', exact: true}).click();
    assert((await booked).ok(), 'Booking failed');
    await page.getByRole('button', {name: 'שלי', exact: true}).click();
    const mine = page.locator('#view-mine .mine-item').filter({hasText: 'יוגה'});
    await mine.waitFor();
    await mine.locator('.attendees-trigger').click();
    await page.getByText('משתתף מדומה א׳', {exact: true}).waitFor();
    await page.getByRole('button', {name: 'סגירת רשימת הנרשמים', exact: true}).click();
    const href = await mine.getByRole('link', {name: '📅 קובץ', exact: true}).getAttribute('href');
    const ics = await page.request.get('http://127.0.0.1:8188' + href);
    assert(ics.ok() && (await ics.text()).includes('BEGIN:VEVENT'), 'ICS export failed');
    await cancel(mine.getByRole('button', {name: 'ביטול הרשמה', exact: true}));
    await mine.waitFor({state: 'detached'});
    await page.getByRole('button', {name: 'לוח', exact: true}).click();
    const full = page.locator('.session').filter({has: page.getByRole('button', {name: 'המתנה', exact: true})}).first();
    const joined = page.waitForResponse(r => r.url().endsWith('/api/standby') && r.request().method() === 'POST');
    await full.getByRole('button', {name: 'המתנה', exact: true}).click();
    assert((await joined).ok(), 'Waitlist join failed');
    await page.getByRole('button', {name: 'שלי', exact: true}).click();
    const waiting = page.locator('#view-mine .mine-item').filter({hasText: 'אימון כוח'});
    await waiting.waitFor();
    await cancel(waiting.getByRole('button', {name: 'צא מהמתנה', exact: true}));
    await waiting.waitFor({state: 'detached'});
    await page.getByRole('button', {name: 'יומן', exact: true}).click();
    await page.locator('.journal-card').first().waitFor();
    await selectClub(202);
    await page.locator('.journal-card').first().waitFor();
    await page.locator('.journal-card').first().click();
    await page.locator('#journalNotes').fill('בדיקת ממשק מלאה · נתון מדומה');
    await page.locator('dialog[open]').getByRole('button', {name: 'שמור', exact: true}).click();
    await page.locator('dialog[open]').waitFor({state: 'hidden'});
    await selectClub(101);
    await page.locator('.journal-card').first().waitFor();
    await page.locator('.journal-card').first().click();
    assert((await page.locator('#journalNotes').inputValue()) === '', 'Other club journal leaked');
    await page.locator('dialog[open]').getByRole('button', {name: 'חזרה', exact: true}).click();
    await page.getByRole('button', {name: 'לוח', exact: true}).click();
    await page.locator('.session').first().waitFor();
    await page.setViewportSize({width: 1440, height: 1000});
    await page.screenshot({path: '.playwright-mcp/fizikal-parity-desktop.png', fullPage: true});
    await page.setViewportSize({width: 390, height: 844});
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    assert(!overflow, 'Mobile has horizontal overflow');
    await page.screenshot({path: '.playwright-mcp/fizikal-parity-mobile.png', fullPage: true});
    await page.setViewportSize({width: 1440, height: 1000});
    assert(errors.length === 0, 'Browser errors: ' + errors.join('; '));
    return {booking: true, cancellation: true, waitlist: true, attendees: true,
      ics: true, journalIsolation: true, mobileOverflow: false, errors,
      confirmations: await page.evaluate(() => window.__parityConfirmations.length)};
  } finally {
    page.off('pageerror', onError);
    await page.evaluate(() => {
      if (window.__parityConfirm) window.confirm = window.__parityConfirm;
      delete window.__parityConfirm;
      delete window.__parityConfirmations;
    });
  }
}
