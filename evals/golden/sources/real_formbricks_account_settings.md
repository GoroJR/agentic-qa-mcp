# Ground truth: Formbricks account settings

`evals/golden/real_formbricks_account_settings.json` claims its scenarios come from
real merged tests. This file is the evidence for that claim, so the mapping can be
checked rather than taken on trust.

## Provenance

| | |
| --- | --- |
| Project | [formbricks/formbricks](https://github.com/formbricks/formbricks) |
| File | `apps/web/playwright/account-settings.spec.ts` |
| Branch | `main` |
| Fetched | 2026-12-23 |
| Lines | 156 |
| SHA-256 | `c07055140984cbee4e9f69fac17d493a9d55ce2e34f9fd17baa338e8fd2a4820` |
| Raw URL | <https://raw.githubusercontent.com/formbricks/formbricks/main/apps/web/playwright/account-settings.spec.ts> |

Re-fetch and confirm the file has not moved on since:

```bash
curl -sSL https://raw.githubusercontent.com/formbricks/formbricks/main/apps/web/playwright/account-settings.spec.ts \
  | sha256sum
```

A different hash does not mean the golden case is wrong - it means the upstream suite
has changed and the mapping below is worth re-reading.

**The file itself is not vendored into this repository.** Formbricks is AGPL-licensed,
and copying a source file wholesale into a differently-licensed personal project
creates a licensing question nobody needs. Short excerpts for attribution and review
are quoted below; the URL above gets you the original.

## Scenario mapping

Each scenario in the golden case corresponds to a real assertion in that file. Line
numbers are as of the fetch above.

| Scenario | Line | The real assertion |
| --- | --- | --- |
| S1 | 52 | `await test.step("the back arrow returns to the workspace you came from", async () => {` |
| S2 | 77 | `await expect(alertSwitch()).not.toBeChecked();` |
| S3 | 85 | `await expect(page.getByText("Notification settings updated")).toBeVisible();` |
| S4 | 88 | `await page.reload({ waitUntil: "domcontentloaded" });` |
| S5 | 91 | `expect(notificationSettings).toMatchObject({ alert: { [survey.id]: true } });` |
| S6 | 94 | `await test.step("stop auto-subscribing to the organization's new surveys", async () => {` |
| S7 | 100 | `// Flipping a second switch keeps the first: each change is applied to what is stored.` |
| S8 | 106 | `await test.step("turn the alert off from the link in an alert email", async () => {` |
| S9 | 121 | `await expect(nameInput).toHaveValue(name);` |
| S10 | 130 | `await expect.poll(async () => (await storedUser(user.id)).name).toBe(`Renamed ${run}`);` |
| S11 | 133 | `await test.step("change the email address, confirmed with the password", async () => {` |
| S12 | 148 | `expect((await storedUser(user.id)).email).toBe(`account-${run}@example.com`);` |
| S13 | 152 | `await expect(page.getByText("Email changed successfully")).toBeVisible();` |
| S14 | 81 | `await expect(toggle).toBeInViewport({ ratio: 1 });` |

## Why this case earns its place

Three things their suite does that a generated suite usually does not. These are the
reason this golden case is worth more than a synthetic one:

**S7 - a partial update must stay partial.** After turning on a survey alert, the test
turns off auto-subscribe and then asserts that *both* settings hold their new values.
That catches the bug where a settings endpoint writes the whole object and silently
resets whatever the request did not mention. Almost no generated suite thinks to test
the interaction between two independent settings.

**S12/S13 - nothing changes until confirmation.** The email-change test asserts that
after submitting the change, the stored address is *still the old one*. Only opening
the verification link changes it. A generated suite will happily test "change email ->
email changed" and never check the gap in between, which is exactly where real
verification bugs live.

**S5/S10 - read from storage, not from the screen.** The assertions go to the database
(`storedUser(user.id)`) rather than re-reading the form. A UI that shows the new value
while persisting nothing passes a screen-only test.

All three are backend concerns, and all three are why `v2` of the framework splits
backend coverage out of the single `Integration` layer that `v1` uses. Running this
golden case under both frameworks is the cleanest way to see whether that split
actually buys coverage:

```bash
python -m evals.run_evals --cases real_formbricks_account_settings --framework v1 --no-judge
python -m evals.run_evals --cases real_formbricks_account_settings --framework v2 --no-judge
```

## A caveat worth keeping

The `acceptance_criteria` text in the golden case is **reconstructed** from these tests.
Formbricks did not publish a requirements document; the AC was written backwards from
observed behaviour. So the scenarios are authoritative and the AC wording is secondhand.
Were a real ticket for this feature available, it would be the better input.
