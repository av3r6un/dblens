import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
const buffer = execFileSync(
  resolve("../.venv/bin/python"),
  [
    "-c",
    `import sqlite3,sys
db=sqlite3.connect(':memory:')
db.execute("create table customers(id INTEGER PRIMARY KEY,name text, city text, balance real, notes text)")
db.executemany("insert into customers values (?,?,?,?,?)",[(n,"Customer "+str(n),"Madrid",n*1.25,"<b>test</b>") for n in range(1,111)])
db.execute("create table empty(code text)")
db.execute("create table records(v text)")
db.executemany("insert into records values (?)", (("payload",) for _ in range(60000)))
sys.stdout.buffer.write(db.serialize())`,
  ],
  { maxBuffer: 4000000 },
);
for (const width of [1440, 768, 360]) {
  test.describe(width + "px", () => {
    test.use({ viewport: { width, height: 800 }, hasTouch: width < 1000 });
    test("sign in, import, browse, reconnect and sign out", async ({
      page,
      context,
    }, info) => {
      const button = (name) => page.getByRole("button", { name, exact: true });
      page.on("pageerror", (err) => console.error(err.message));
      await page.goto("/");
      await page.getByLabel("Username").fill("viewer");
      await page.getByLabel("Password").fill(process.env.TEST_PASSWORD);
      await button("Sign in").click();
      const nav = async () => {
        if (width < 1000) {
          await button("Open navigation").tap();
          await expect(button("Close navigation")).toBeFocused();
        }
      };
      await nav();
      await button("Import database").click();
      await expect(page.getByText(/Up to 256 MiB/)).toBeVisible();
      await page.getByLabel("SQLite file").setInputFiles({
        name: "archive.db",
        mimeType: "application/octet-stream",
        buffer,
      });
      await button("Import snapshot").click();
      if (width === 1440) {
        await expect(page.getByRole("progressbar")).toBeVisible();
        await page.reload();
        await expect(
          page.getByRole("dialog", { name: "Import report" }),
        ).toBeVisible();
      }
      await expect(
        page.getByText(/^archive_[a-f0-9]{32}\.sqlite$/),
      ).toBeVisible({ timeout: 20000 });
      await button("Browse database").click();
      await expect(page.locator("tbody tr")).toHaveCount(50);
      await page.reload();
      await expect(page.locator("tbody tr")).toHaveCount(50);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      await page.screenshot({ path: info.outputPath("workspace.png") });
      await page.getByRole("columnheader", { name: /name/ }).click();
      await expect(page.locator("tbody tr").nth(1)).toContainText(
        "Customer 10",
      );
      await button("Next page").click();
      await expect(page.getByText("51–100 of 110 rows")).toBeVisible();
      await button("Previous page").click();
      await expect(page.getByText("1–50 of 110 rows")).toBeVisible();
      await button("Next page").click();
      await expect(page.getByText("51–100 of 110 rows")).toBeVisible();
      const pageSize = page.getByRole("button", { name: /^Rows per page/ });
      const option = (name) => page.getByRole("option", { name, exact: true });
      const selectOption = async (name) =>
        width < 1000 ? option(name).tap() : option(name).click();
      await pageSize.press("Enter");
      const limits = page.getByRole("listbox", { name: "Rows per page" });
      await expect(limits).toBeFocused();
      await expect(limits.getByRole("option")).toHaveCount(4);
      await page.screenshot({ path: info.outputPath("page-size.png") });
      if (width < 1000) await selectOption("25 / page");
      else {
        await limits.press("ArrowUp");
        await limits.press("Enter");
      }
      await expect(page.getByText("1–25 of 110 rows")).toBeVisible();
      await expect(button("Previous page")).toBeDisabled();
      await expect(pageSize).toBeFocused();
      await expect(page.locator("tbody tr")).toHaveCount(25);
      await button("Filter").click();
      const column = page.getByRole("button", { name: /^Column,/ });
      const condition = page.getByRole("button", { name: /^Condition,/ });
      await column.click();
      const search = page.getByRole("combobox", { name: "Search columns" });
      await expect(search).toBeFocused();
      await page.screenshot({ path: info.outputPath("column-picker.png") });
      await search.fill("nam");
      await search.press("Enter");
      await expect(condition).toHaveText("Contains");
      await condition.click();
      const conditions = page.getByRole("listbox", { name: "Condition" });
      await expect(conditions).toBeVisible();
      await page.screenshot({ path: info.outputPath("condition-picker.png") });
      await conditions.press("Escape");
      await expect(condition).toBeFocused();
      await condition.click();
      await selectOption("Is null");
      await expect(page.getByLabel("Value")).toBeHidden();
      await condition.click();
      await selectOption("Equals");
      await page.getByLabel("Value").fill("Customer 99");
      await button("Apply filter").click();
      await expect(page.locator("tbody tr")).toHaveCount(1);
      await button("Filter · 1").click();
      await column.click();
      await selectOption("id");
      await condition.click();
      await expect(option("Contains")).toHaveCount(0);
      await selectOption("Greater than");
      await button("Close").click();
      await button("Filter · 1").click();
      await expect(column).toHaveText("name");
      await expect(condition).toHaveText("Equals");
      await button("Close").click();
      await button("Inspect row 99").press("Enter");
      await expect(
        page.getByRole("dialog").getByText("<b>test</b>"),
      ).toBeVisible();
      await page.keyboard.press("Escape");
      await button("Schema").click();
      await expect(page.getByText("Source definitions")).toBeVisible();
      await nav();
      await page.getByRole("button", { name: /empty/ }).click();
      await expect(page.getByText("This table is empty")).toBeVisible();
      // Two snapshots with the same filename must be distinguishable and selectable.
      const firstId = page.url().split("#/")[1].split("/")[0];
      await nav();
      await button("Import database").click();
      await page.getByLabel("SQLite file").setInputFiles({
        name: "archive.db",
        mimeType: "application/octet-stream",
        buffer,
      });
      await button("Import snapshot").click();
      await button("Browse database").click();
      await expect(page.locator("tbody tr")).toHaveCount(50);
      await nav();
      const picker = page.getByRole("button", { name: /^Select database/ });
      const combo = page.getByRole("combobox", { name: "Search databases" });
      const options = page.getByRole("listbox", { name: "Databases" });
      await picker.press("Enter");
      await expect(combo).toBeFocused();
      await expect(options.getByRole("option", { selected: true })).toHaveCount(
        1,
      );
      await page.screenshot({ path: info.outputPath("database-selector.png") });
      await combo.press("ArrowDown");
      const next = await combo.getAttribute("aria-activedescendant");
      expect(next).not.toEqual(
        await options
          .getByRole("option", { selected: true })
          .getAttribute("id"),
      );
      await combo.fill("missing-database");
      await expect(page.getByText("No matching databases")).toBeVisible();
      await combo.press("Escape");
      await expect(picker).toBeFocused();
      await expect(options).toBeHidden();
      if (width < 1000) {
        await picker.tap();
        await options
          .getByRole("option")
          .filter({ hasText: firstId.slice(0, 6) })
          .tap();
      } else {
        await picker.click();
        await page.locator(".crumb").click();
        await expect(options).toBeHidden();
        await picker.click();
        await combo.fill(firstId);
        await expect(options.getByRole("option")).toHaveCount(1);
        await combo.press("Enter");
      }
      await expect(page).toHaveURL(new RegExp(firstId));
      await expect(page.locator("tbody tr")).toHaveCount(50);
      await nav();
      await picker.press("Enter");
      await expect(combo).toHaveValue("");
      await expect(combo).toHaveAttribute(
        "aria-activedescendant",
        new RegExp(firstId + "$"),
      );
      await combo.press("Escape");
      if (width < 1000) await button("Close navigation").tap();
      await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
      const urls = await page.evaluate(async () =>
        Promise.all(
          (await caches.keys()).map(async (k) =>
            (await (await caches.open(k)).keys()).map((r) => r.url),
          ),
        ),
      );
      expect(urls.flat().length).toBeGreaterThan(3);
      expect(urls.flat().some((u) => /\/(api|auth)\//.test(u))).toBe(false);
      await context.setOffline(true);
      await expect(page.getByText("You’re offline")).toBeVisible();
      await page.reload();
      await expect(page.getByText("You’re offline")).toBeVisible();
      await context.setOffline(false);
      await nav();
      await button("Sign out").click();
      await expect(button("Sign in")).toBeVisible();
      await page.goBack();
      await expect(page.locator("tbody tr")).toHaveCount(0);
      expect(
        await page.evaluate(() => localStorage.length + sessionStorage.length),
      ).toBe(0);
    });
  });
}
