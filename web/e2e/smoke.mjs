import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../..");
const webBase = process.env.LABKIT_WEB_BASE || "http://127.0.0.1:5273";
const edge =
  process.env.LABKIT_EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const outDir = process.env.LABKIT_EVIDENCE_DIR
  ? path.resolve(process.env.LABKIT_EVIDENCE_DIR)
  : path.join(repoRoot, "evidence", "ui");
fs.mkdirSync(outDir, { recursive: true });

const manifest = {
  generated_at: new Date().toISOString(),
  web_base: webBase,
  browser: edge,
  viewport: { width: 1440, height: 1000 },
  assertions: [],
  screenshots: [],
};

const browser = await chromium.launch({
  executablePath: edge,
  headless: true,
  args: ["--disable-gpu"],
});

function record(name, ok, detail = "") {
  manifest.assertions.push({ name, ok, detail });
  if (!ok) throw new Error(`断言失败 ${name}: ${detail}`);
}

async function switchUser(page, userId) {
  await page.getByLabel("当前用户").selectOption(String(userId));
  await page.waitForFunction(
    (id) => document.querySelector('select[aria-label="当前用户"]')?.value === String(id),
    userId
  );
  await page.waitForTimeout(250);
}

async function openTab(page, name, heading = name) {
  await page.getByRole("button", { name, exact: true }).click();
  await page.getByRole("heading", { name: heading, exact: true }).waitFor();
}

async function shoot(page, name, caption) {
  await page.evaluate(() => window.scrollTo(0, 0));
  const file = path.join(outDir, name);
  await page.screenshot({ path: file, fullPage: true });
  const buffer = fs.readFileSync(file);
  const width = buffer.readUInt32BE(16);
  const height = buffer.readUInt32BE(20);
  manifest.screenshots.push({
    file: path.posix.join("evidence/ui", name),
    caption,
    width,
    height,
    sha256: crypto.createHash("sha256").update(buffer).digest("hex"),
  });
}

try {
  const page = await browser.newPage({
    viewport: manifest.viewport,
    deviceScaleFactor: 1,
  });
  await page.goto(`${webBase}/?user=1`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "试剂领用与危化品管控台" }).waitFor();
  await page.waitForFunction(
    () => document.querySelector('select[aria-label="当前用户"]')?.value === "1"
  );
  record("中文主标题可见", await page.getByText("实验室安全管理").isVisible());

  await switchUser(page, 18);
  await openTab(page, "复核台", "危化品复核台");
  await page.getByText("危化品领用待复核").first().waitFor();
  const pendingCard = page.locator(".request-card").filter({ hasText: "危化品领用待复核" });
  record("待复核单显示正确文案", await pendingCard.getByText("待复核", { exact: true }).isVisible());
  await shoot(
    page,
    "02-review-pending.png",
    "审批人 18 打开复核台：危化品申请处于待复核，显示通过与驳回"
  );
  await pendingCard.getByRole("button", { name: "通过", exact: true }).click();
  await page.getByText("暂无待复核申请").waitFor();
  record("复核通过后队列清空", true);

  await openTab(page, "库存看板");
  await page.getByText("危化品 01").first().waitFor();
  record("库存看板含危化品行", true);
  await shoot(
    page,
    "03-inventory.png",
    "库存看板：52 种试剂、120 个批次的可用量与过期量"
  );

  await openTab(page, "效期预警");
  await page.getByText("紧急", { exact: true }).first().waitFor();
  record("效期预警含紧急等级", true);
  await shoot(
    page,
    "04-expiry-alerts.png",
    "效期预警：三十天内到期批次，七天内标为紧急"
  );

  await switchUser(page, 1);
  await openTab(page, "领用申请");
  await page.waitForFunction(
    () => document.querySelector('select[aria-label="试剂"]')?.options.length >= 52
  );
  const reagentSelect = page.getByLabel("试剂");
  const firstReagent = await reagentSelect.locator("option").first().getAttribute("value");
  await reagentSelect.selectOption(firstReagent);
  await page.getByLabel("数量").fill("1");
  await page.getByLabel("备注").fill("端到端验收");
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const flowCard = page.locator(".request-card").filter({ hasText: "端到端验收" });
  await flowCard.waitFor();
  record("草稿保存后在列表回显", await flowCard.getByText("草稿", { exact: true }).isVisible());
  await flowCard.getByRole("button", { name: "提交", exact: true }).click();
  await flowCard.getByText("待发放", { exact: true }).waitFor();
  record("普通试剂提交后为待发放", true);

  await switchUser(page, 14);
  await flowCard.getByRole("button", { name: "发放", exact: true }).click();
  await flowCard.getByText("已发放", { exact: true }).waitFor();
  record("库管发放后状态为已发放", true);

  await switchUser(page, 1);
  await flowCard.getByRole("button", { name: "签收", exact: true }).click();
  await flowCard.getByText("已签收", { exact: true }).waitFor();
  record("申请人签收后状态为已签收", true);
  record("签收后无后续操作按钮", (await flowCard.locator("button").count()) === 0);
  await shoot(
    page,
    "01-request-flow-received.png",
    "申请人 1 的领用申请完成草稿、提交、库管发放与签收，签收后操作锁定"
  );

  const hashes = manifest.screenshots.map((item) => item.sha256);
  record("四张截图哈希互不相同", new Set(hashes).size === manifest.screenshots.length);
  manifest.result = "passed";
  fs.writeFileSync(
    path.join(outDir, "manifest.json"),
    `${JSON.stringify(manifest, null, 2)}\n`,
    "utf8"
  );
  process.stdout.write(`${JSON.stringify({ result: "passed", assertions: manifest.assertions.length, screenshots: manifest.screenshots.length })}\n`);
} catch (error) {
  manifest.result = "failed";
  manifest.error = String(error?.stack || error);
  fs.writeFileSync(
    path.join(outDir, "manifest.json"),
    `${JSON.stringify(manifest, null, 2)}\n`,
    "utf8"
  );
  process.stderr.write(`${manifest.error}\n`);
  process.exitCode = 1;
} finally {
  await browser.close();
}
