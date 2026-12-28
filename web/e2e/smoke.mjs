import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, "../..");
const webBase = process.env.LABKIT_WEB_BASE || "http://127.0.0.1:5273";
const apiBase = process.env.LABKIT_API_BASE || "http://127.0.0.1:8207";
const edge =
  process.env.LABKIT_EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const outDir = process.env.LABKIT_EVIDENCE_DIR
  ? path.resolve(process.env.LABKIT_EVIDENCE_DIR)
  : path.join(repoRoot, "evidence", "ui");
const readingsDir = path.join(outDir, "readings");
fs.mkdirSync(readingsDir, { recursive: true });

const manifest = {
  generated_at: new Date().toISOString(),
  web_base: webBase,
  api_base: apiBase,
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

function sha256(value) {
  return crypto.createHash("sha256").update(value).digest("hex");
}

async function apiCall(method, apiPath, userId, body = undefined) {
  const headers = { "X-User-Id": String(userId), Accept: "application/json" };
  const init = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const response = await fetch(`${apiBase}/api/v1${apiPath}`, init);
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    throw new Error(
      `接口准备失败 ${method} ${apiPath} user=${userId} status=${response.status} body=${JSON.stringify(payload)}`
    );
  }
  return payload;
}

async function createAndSubmit(userId, labId, reagentId, quantity, note) {
  const created = await apiCall("POST", "/requests", userId, {
    lab_id: labId,
    items: [{ reagent_id: reagentId, quantity }],
    note,
  });
  await apiCall("POST", `/requests/${created.id}/submit`, userId);
  return created;
}

async function gotoUser(page, userId) {
  await page.goto(`${webBase}/?user=${userId}`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "试剂领用与危化品管控台" }).waitFor();
  await page.waitForFunction(
    (id) => document.querySelector('select[aria-label="当前用户"]')?.value === String(id),
    userId
  );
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

function latinWordsIn(renderedText) {
  const scrubbed = renderedText.replace(
    /\b(?:LOT-\d{6}-\d{3}|[RH]-\d{3}|#\d+)\b/g,
    " "
  );
  return [...new Set(scrubbed.match(/[A-Za-z]{4,}/g) ?? [])];
}

async function shoot(page, name, caption) {
  await page.evaluate(() => window.scrollTo(0, 0));
  const renderedText = await page.locator("body").innerText();
  const latinWords = latinWordsIn(renderedText);
  const readingName = name.replace(/\.png$/, ".txt");
  const readingPath = path.join(readingsDir, readingName);
  fs.writeFileSync(readingPath, renderedText, "utf8");
  record(`渲染文本无拉丁文案：${name}`, latinWords.length === 0, latinWords.join(","));

  const file = path.join(outDir, name);
  await page.screenshot({ path: file, fullPage: true });
  const buffer = fs.readFileSync(file);
  manifest.screenshots.push({
    file: path.posix.join("evidence/ui", name),
    caption,
    width: buffer.readUInt32BE(16),
    height: buffer.readUInt32BE(20),
    sha256: sha256(buffer),
    rendered_text_file: path.posix.join("evidence/ui/readings", readingName),
    rendered_text_sha256: sha256(renderedText),
    latin_words: latinWords,
  });
}

try {
  const page = await browser.newPage({
    viewport: manifest.viewport,
    deviceScaleFactor: 1,
  });
  await gotoUser(page, 1);
  await openTab(page, "领用申请");
  await page.waitForFunction(
    () => document.querySelector('select[aria-label="试剂"]')?.options.length >= 52
  );
  record("中文主标题可见", await page.getByText("实验室安全管理").isVisible());
  await shoot(
    page,
    "01-request-list-main.png",
    "主视图：成员 1 的领用申请列表，含状态筛选、分页与草稿表单"
  );

  const reagents = (await apiCall("GET", "/reagents?page_size=100", 1)).items;
  const inventory = (await apiCall("GET", "/inventory", 1)).items;
  const users = (await apiCall("GET", "/users", 1)).items;
  const labByUser = new Map(users.map((row) => [row.id, row.lab_id]));
  const inventoryById = new Map(inventory.map((row) => [row.id, row]));
  const normalReagents = reagents.filter((row) => !row.is_hazardous);
  const hazardForSelf = reagents.find((row) => row.code === "H-002");
  const hazardForMember = reagents.find((row) => row.code === "H-003");
  if (!hazardForSelf || !hazardForMember) throw new Error("种子缺少危化品 H-002/H-003");

  // Review desk: pending, self-review blocked, non-qualified hint, reject/approve endings.
  await gotoUser(page, 18);
  await openTab(page, "复核台", "危化品复核台");
  const seededPending = page
    .locator(".request-card")
    .filter({ hasText: "危化品领用待复核" });
  await seededPending.waitFor();
  record(
    "待复核单显示待复核",
    await seededPending.getByText("待复核", { exact: true }).isVisible()
  );
  await shoot(
    page,
    "02-review-pending.png",
    "审批人 18 打开复核台：成员 2 的危化品申请处于待复核，显示通过与驳回"
  );

  await createAndSubmit(18, 1, hazardForSelf.id, 1, "本人提交的危化品");
  await createAndSubmit(4, 1, hazardForMember.id, 1, "无资质复核提示");
  await gotoUser(page, 18);
  await openTab(page, "复核台", "危化品复核台");
  const selfPending = page
    .locator(".request-card")
    .filter({ hasText: "本人提交的危化品" });
  await selfPending.waitFor();
  record(
    "本人复核卡片显示禁止提示",
    await selfPending.getByText("不能复核本人申请", { exact: true }).isVisible()
  );
  record(
    "本人复核卡片无通过按钮",
    (await selfPending.getByRole("button", { name: "通过", exact: true }).count()) === 0
  );
  await shoot(
    page,
    "03-review-self-blocked.png",
    "审批人 18 查看本人提交的危化品：显示不能复核本人申请且无操作按钮"
  );

  await gotoUser(page, 4);
  await openTab(page, "复核台", "危化品复核台");
  const memberPending = page
    .locator(".request-card")
    .filter({ hasText: "无资质复核提示" });
  await memberPending.waitFor();
  record(
    "普通成员看到仅具资质提示",
    await memberPending.getByText("仅具资质审批人可复核", { exact: true }).isVisible()
  );
  record(
    "普通成员无复核按钮",
    (await memberPending.getByRole("button", { name: "通过", exact: true }).count()) === 0
  );
  await shoot(
    page,
    "04-review-nonqualified.png",
    "成员 4 查看复核台：显示仅具资质审批人可复核且不渲染按钮"
  );

  await gotoUser(page, 18);
  await openTab(page, "复核台", "危化品复核台");
  const rejectPending = page
    .locator(".request-card")
    .filter({ hasText: "危化品领用待复核" });
  await rejectPending.getByRole("button", { name: "驳回", exact: true }).click();
  await rejectPending.waitFor({ state: "detached" });
  record("审批人 18 驳回成员 2 的危化品申请", true);

  await gotoUser(page, 19);
  await openTab(page, "复核台", "危化品复核台");
  const otherPending = page
    .locator(".request-card")
    .filter({ hasText: "无资质复核提示" });
  await otherPending.getByRole("button", { name: "通过", exact: true }).click();
  await otherPending.waitFor({ state: "detached" });
  const ownPending = page
    .locator(".request-card")
    .filter({ hasText: "本人提交的危化品" });
  await ownPending.getByRole("button", { name: "驳回", exact: true }).click();
  await ownPending.waitFor({ state: "detached" });
  await page.getByText("暂无待复核申请").waitFor();
  record("审批人 19 通过他人申请并驳回审批人 18 的本人申请", true);

  await gotoUser(page, 18);
  await openTab(page, "复核台", "危化品复核台");
  await page.getByText("暂无待复核申请").waitFor();
  await shoot(
    page,
    "05-review-empty-after-actions.png",
    "审批人 18 的复核台结束态：通过/驳回后队列为空，显示暂无待复核申请"
  );

  await gotoUser(page, 2);
  await openTab(page, "领用申请");
  const rejectedDraft = page
    .locator(".request-card")
    .filter({ hasText: "危化品领用待复核" });
  await rejectedDraft.waitFor();
  record(
    "被驳回申请显示草稿",
    await rejectedDraft.getByText("草稿", { exact: true }).isVisible()
  );
  record(
    "被驳回申请保留驳回原因",
    (await rejectedDraft.innerText()).includes("驳回原因：请修改后重新提交")
  );
  await shoot(
    page,
    "06-draft-rejected.png",
    "成员 2 的申请被驳回后回到草稿，保留驳回原因并可重新提交"
  );

  // Main request flow: draft -> approved -> issued -> received.
  const mainReagent = normalReagents.find((row) => row.code === "R-001");
  if (!mainReagent) throw new Error("种子缺少普通试剂 R-001");
  const usedByMember1 = new Set([mainReagent.id]);
  await gotoUser(page, 1);
  await openTab(page, "领用申请");
  await page.waitForFunction(
    () => document.querySelector('select[aria-label="试剂"]')?.options.length >= 52
  );
  const reagentSelect = page.getByLabel("试剂");
  const optionValue = await reagentSelect
    .locator("option")
    .filter({ hasText: mainReagent.code })
    .getAttribute("value");
  await reagentSelect.selectOption(optionValue);
  await page.getByLabel("数量").fill("1");
  await page.getByLabel("备注").fill("端到端验收");
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  const flowCard = page.locator(".request-card").filter({ hasText: "端到端验收" });
  await flowCard.waitFor();
  record("草稿保存后在列表回显", await flowCard.getByText("草稿", { exact: true }).isVisible());
  await flowCard.getByRole("button", { name: "提交", exact: true }).click();
  await flowCard.getByText("待发放", { exact: true }).waitFor();
  await shoot(
    page,
    "07-approved-awaiting-issue.png",
    "成员 1 提交普通试剂申请后进入待发放，等待库管处理"
  );

  await switchUser(page, 14);
  await flowCard.getByRole("button", { name: "发放", exact: true }).waitFor();
  await flowCard.getByRole("button", { name: "发放", exact: true }).click();
  await flowCard.getByText("已发放", { exact: true }).waitFor();
  record("库管发放后状态为已发放", true);

  await switchUser(page, 1);
  const receiveButton = flowCard.getByRole("button", { name: "签收", exact: true });
  await receiveButton.waitFor();
  await shoot(
    page,
    "08-issued-awaiting-receipt.png",
    "成员 1 查看已发放申请：状态为已发放，出现签收按钮"
  );
  await receiveButton.click();
  await flowCard.getByText("已签收", { exact: true }).waitFor();
  record("申请人签收后状态为已签收", true);
  record("签收后无后续操作按钮", (await flowCard.locator("button").count()) === 0);
  await shoot(
    page,
    "09-request-received-locked.png",
    "成员 1 签收后的结束态：已签收且无任何后续操作按钮"
  );

  // API fixture for a partially issued request rendered by the real UI.
  const partialReagent = normalReagents.find((row) => row.code === "R-002");
  if (!partialReagent) throw new Error("种子缺少普通试剂 R-002");
  usedByMember1.add(partialReagent.id);
  const partialCreated = await createAndSubmit(1, 1, partialReagent.id, 3, "部分发放演示");
  await apiCall("POST", `/requests/${partialCreated.id}/issue`, 14, {
    items: [{ reagent_id: partialReagent.id, quantity: 1 }],
  });
  await gotoUser(page, 1);
  await openTab(page, "领用申请");
  const partialCard = page.locator(".request-card").filter({ hasText: "部分发放演示" });
  await partialCard.waitFor();
  record(
    "部分发放状态显示部分发放",
    await partialCard.getByText("部分发放", { exact: true }).isVisible()
  );
  record("部分发放卡片显示已发数量", (await partialCard.innerText()).includes("已发 1 瓶"));
  await shoot(
    page,
    "10-request-partially-issued.png",
    "成员 1 查看部分发放申请：状态为部分发放，已发 1 瓶/申请 3 瓶"
  );

  // Error path 1: daily limit exceeded.
  const insuffTarget = normalReagents.find((row) => {
    const stock = inventoryById.get(row.id);
    return (
      !usedByMember1.has(row.id) &&
      stock &&
      stock.available_quantity > row.daily_limit &&
      stock.available_quantity <= 12 * row.daily_limit + 1
    );
  });
  if (!insuffTarget) throw new Error("未找到可触发库存不足的普通试剂");
  const dailyTarget = normalReagents.find((row) => {
    const stock = inventoryById.get(row.id);
    return (
      row.id !== insuffTarget.id &&
      !usedByMember1.has(row.id) &&
      stock &&
      stock.available_quantity >= row.daily_limit + 1
    );
  });
  if (!dailyTarget) throw new Error("未找到可触发每日限量的普通试剂");
  usedByMember1.add(dailyTarget.id);
  await createAndSubmit(
    1,
    1,
    dailyTarget.id,
    dailyTarget.daily_limit + 1,
    "每日限量错误"
  );
  await gotoUser(page, 14);
  await openTab(page, "领用申请");
  const dailyCard = page.locator(".request-card").filter({ hasText: "每日限量错误" });
  await dailyCard.getByRole("button", { name: "发放", exact: true }).click();
  const dailyAlert = page.getByRole("alert");
  await dailyAlert.getByText(/超过每日限量，需特批/).waitFor();
  record("每日限量错误显示特批指引", true);
  await shoot(
    page,
    "11-error-daily-limit.png",
    "库管 14 发放超每日限量申请被拒：错误提示超过每日限量，需特批"
  );

  // Error path 2: eligible stock insufficient after a prior legal issue.
  usedByMember1.add(insuffTarget.id);
  const initialInsuffStock = inventoryById.get(insuffTarget.id).available_quantity;
  let remainingStock = initialInsuffStock;
  for (const userId of [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]) {
    if (remainingStock <= 1) break;
    const take = Math.min(insuffTarget.daily_limit, remainingStock - 1);
    const occupied = await createAndSubmit(
      userId,
      labByUser.get(userId),
      insuffTarget.id,
      take,
      `占用库存演示-${userId}`
    );
    await apiCall("POST", `/requests/${occupied.id}/issue`, 14);
    remainingStock -= take;
  }
  if (remainingStock !== 1) {
    throw new Error(`库存占用准备未收敛，剩余 ${remainingStock}`);
  }
  const remainingStockForMember1 = remainingStock;
  await createAndSubmit(
    1,
    1,
    insuffTarget.id,
    remainingStockForMember1 + 1,
    "库存不足错误"
  );
  await gotoUser(page, 14);
  await openTab(page, "领用申请");
  const insuffCard = page.locator(".request-card").filter({ hasText: "库存不足错误" });
  await insuffCard.getByRole("button", { name: "发放", exact: true }).click();
  const insuffAlert = page.getByRole("alert");
  await insuffAlert.getByText(/可用库存不足/).waitFor();
  record("库存不足错误显示可用库存不足", true);
  await shoot(
    page,
    "12-error-insufficient-stock.png",
    "库管 14 发放库存不足申请被拒：错误提示可用库存不足"
  );

  // Error path 3: stale UI action after another actor received the request.
  const lockTarget = normalReagents.find((row) => !usedByMember1.has(row.id));
  if (!lockTarget) throw new Error("未找到可用于锁定冲突的普通试剂");
  usedByMember1.add(lockTarget.id);
  const lockedRequest = await createAndSubmit(1, 1, lockTarget.id, 1, "锁定冲突演示");
  await gotoUser(page, 14);
  await openTab(page, "领用申请");
  const lockedCard = page.locator(".request-card").filter({ hasText: "锁定冲突演示" });
  const staleIssueButton = lockedCard.getByRole("button", { name: "发放", exact: true });
  await staleIssueButton.waitFor();
  await apiCall("POST", `/requests/${lockedRequest.id}/issue`, 14);
  await apiCall("POST", `/requests/${lockedRequest.id}/receive`, 1);
  await staleIssueButton.click();
  const lockedAlert = page.getByRole("alert");
  await lockedAlert.getByText(/申请已锁定/).waitFor();
  record("签收后陈旧发放操作显示申请已锁定", true);
  await shoot(
    page,
    "13-error-request-locked.png",
    "库管 14 在申请被签收后点旧发放按钮：错误提示申请已锁定"
  );

  // Filter and pagination interactions.
  await gotoUser(page, 1);
  await openTab(page, "领用申请");
  await page.getByLabel("状态筛选").selectOption("received");
  const filteredCard = page.locator(".request-card").filter({ hasText: "端到端验收" });
  await filteredCard.waitFor();
  record("状态筛选切换到已签收", (await page.locator(".request-card").count()) === 2);
  await shoot(
    page,
    "14-filter-received.png",
    "成员 1 将状态筛选切换到已签收：仅显示已在签收终态的两条申请"
  );
  await page.getByLabel("状态筛选").selectOption("");
  await page.getByRole("button", { name: "下一页", exact: true }).click();
  await page.getByText("第 2 页", { exact: true }).waitFor();
  record("分页下一页切换成功", true);
  await shoot(
    page,
    "15-page-2.png",
    "成员 1 的全状态申请列表：点击下一页后显示第 2 页"
  );

  await gotoUser(page, 1);
  await openTab(page, "库存看板");
  await page.getByText("危化品 01").first().waitFor();
  await shoot(
    page,
    "16-inventory.png",
    "库存看板：52 种试剂、120 个批次的可用量、过期量与批次明细"
  );
  await openTab(page, "效期预警");
  await page.getByText("紧急", { exact: true }).first().waitFor();
  await shoot(
    page,
    "17-expiry-alerts.png",
    "效期预警：三十天内到期批次，七天内标为紧急、其余标为关注"
  );

  const hashes = manifest.screenshots.map((item) => item.sha256);
  record("十七张截图哈希互不相同", new Set(hashes).size === manifest.screenshots.length);
  record("十七张截图各有渲染文本读数", manifest.screenshots.length === 17);
  record(
    "每个读数文件记录拉丁词扫描结果",
    manifest.screenshots.every(
      (item) => Array.isArray(item.latin_words) && item.latin_words.length === 0
    )
  );
  manifest.result = "passed";
  fs.writeFileSync(
    path.join(outDir, "manifest.json"),
    `${JSON.stringify(manifest, null, 2)}\n`,
    "utf8"
  );
  process.stdout.write(
    `${JSON.stringify({
      result: "passed",
      assertions: manifest.assertions.length,
      screenshots: manifest.screenshots.length,
    })}\n`
  );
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
