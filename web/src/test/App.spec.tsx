import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReviewPanel } from "../components/ReviewPanel";
import { RequestsPanel } from "../components/RequestsPanel";
import { StatusBadge } from "../components/StatusBadge";
import type { IssuanceRequest, Page, Reagent, RequestStatus, User } from "../types";

const member: User = {
  id: 1,
  username: "member01",
  full_name: "成员 01",
  role: "member",
  qualified_reviewer: false,
  lab_id: 1,
};
const keeper: User = {
  id: 14,
  username: "keeper01",
  full_name: "库管 01",
  role: "storekeeper",
  qualified_reviewer: false,
  lab_id: 1,
};
const reviewer: User = {
  id: 18,
  username: "reviewer01",
  full_name: "审批人 01",
  role: "approver",
  qualified_reviewer: true,
  lab_id: 1,
};

const reagent: Reagent = {
  id: 1,
  code: "R-001",
  name: "普通试剂 01",
  category: "无机盐",
  is_hazardous: false,
  daily_limit: 20,
  unit: "瓶",
};

function makeRequest(
  id: number,
  status: RequestStatus,
  overrides: Partial<IssuanceRequest> = {}
): IssuanceRequest {
  return {
    id,
    requester_id: 1,
    requester_name: "成员 01",
    lab_id: 1,
    lab_name: "合成实验室1",
    status,
    note: "常规实验",
    created_at: "2026-12-28T10:00:00+00:00",
    submitted_at: status === "draft" ? null : "2026-12-28T10:01:00+00:00",
    reviewed_by: status === "pending_review" || status === "draft" ? null : 18,
    reviewed_at: null,
    rejection_reason: null,
    issued_at: null,
    received_at: null,
    signed_by: null,
    items: [
      {
        id: id * 10,
        reagent_id: 1,
        reagent_code: "R-001",
        reagent_name: "普通试剂 01",
        is_hazardous: false,
        unit: "瓶",
        requested_qty: 2,
        issued_qty: ["partially_issued", "issued", "received"].includes(status) ? 1 : 0,
        remaining_qty: status === "draft" ? 2 : 1,
      },
    ],
    limit_overrides: [],
    ...overrides,
  };
}

function page<T>(items: T[], total = items.length, hasNext = false): Page<T> {
  return { items, total, page: 1, page_size: 5, has_next: hasNext };
}

function response(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function mockFetch(
  handler: (url: string, init: RequestInit | undefined) => Response | Promise<Response>
) {
  const mocked = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    handler(String(input), init)
  );
  vi.stubGlobal("fetch", mocked);
  return mocked;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("领用申请工作台", () => {
  it("保留状态筛选与页码切换", async () => {
    const first = makeRequest(2, "draft", { note: "第二条" });
    const second = makeRequest(1, "draft", { note: "第一条" });
    const filtered = makeRequest(3, "draft", { note: "筛选命中" });
    const requests = mockFetch((url) => {
      if (url.startsWith("/api/v1/reagents")) return response(page([reagent], 1));
      if (url.includes("status=draft")) return response(page([filtered]));
      if (url.includes("page=2")) return response(page([second]));
      return response(page([first, second], 7, true));
    });

    render(<RequestsPanel currentUser={member} />);
    await screen.findByText("共 7 条申请，按创建时间倒序排列");
    expect(await screen.findByText(/第二条/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    expect(await screen.findByText("第 2 页")).toBeInTheDocument();
    expect(requests.mock.calls.some(([url]) => String(url).includes("page=2"))).toBe(true);

    fireEvent.change(screen.getByLabelText("状态筛选"), { target: { value: "draft" } });
    expect(await screen.findByText("共 1 条申请，按创建时间倒序排列")).toBeInTheDocument();
    expect(await screen.findByText(/筛选命中/)).toBeInTheDocument();
    expect(
      requests.mock.calls.some(
        ([url]) => String(url).includes("page=1") && String(url).includes("status=draft")
      )
    ).toBe(true);
  });

  it("保留草稿保存并回显新申请", async () => {
    let created = false;
    const draft = makeRequest(9, "draft", { note: "滴定实验" });
    const mocked = mockFetch((url, init) => {
      if (url.startsWith("/api/v1/reagents")) return response(page([reagent], 1));
      if (url === "/api/v1/requests" && init?.method === "POST") {
        created = true;
        return response(draft, 201);
      }
      if (url.startsWith("/api/v1/requests")) {
        return response(page(created ? [draft] : [], created ? 1 : 0));
      }
      return response({}, 404);
    });

    render(<RequestsPanel currentUser={member} />);
    await screen.findByRole("option", { name: /普通试剂 01/ });
    fireEvent.change(screen.getByLabelText("数量"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("备注"), { target: { value: "滴定实验" } });
    fireEvent.click(screen.getByRole("button", { name: "保存草稿" }));

    expect(await screen.findByText(/合成实验室1 · 滴定实验/)).toBeInTheDocument();
    const post = mocked.mock.calls.find(
      ([url, init]) => String(url) === "/api/v1/requests" && init?.method === "POST"
    );
    expect(post).toBeTruthy();
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      lab_id: 1,
      items: [{ reagent_id: 1, quantity: 2 }],
      note: "滴定实验",
    });
  });
});

describe("中文状态与角色交互", () => {
  it("状态徽标使用规格规定的中文文案", () => {
    const labels: Array<[RequestStatus, string]> = [
      ["draft", "草稿"],
      ["pending_review", "待复核"],
      ["approved", "待发放"],
      ["partially_issued", "部分发放"],
      ["issued", "已发放"],
      ["received", "已签收"],
    ];
    for (const [status, label] of labels) {
      const view = render(<StatusBadge status={status} />);
      expect(view.getByText(label)).toBeInTheDocument();
      view.unmount();
    }
  });

  it("审批人不能复核本人申请", async () => {
    const selfRequest = makeRequest(7, "pending_review", {
      requester_id: reviewer.id,
      requester_name: reviewer.full_name,
      note: "本人提交的危化品",
    });
    mockFetch((url) => {
      if (url.startsWith("/api/v1/requests")) return response(page([selfRequest], 1));
      return response({}, 404);
    });
    render(<ReviewPanel currentUser={reviewer} />);
    expect(await screen.findByText(/本人提交的危化品/)).toBeInTheDocument();
    expect(screen.getByText("不能复核本人申请")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "通过" })).not.toBeInTheDocument();
  });

  it("每日限量被拒时给出特批指引", async () => {
    const approved = makeRequest(5, "approved", { note: "超限申请" });
    mockFetch((url, init) => {
      if (url.startsWith("/api/v1/reagents")) return response(page([reagent], 1));
      if (url.endsWith("/issue") && init?.method === "POST") {
        return response(
          { detail: { code: "daily_limit_exceeded", message: "需要限量特批" } },
          409
        );
      }
      if (url.startsWith("/api/v1/requests")) return response(page([approved], 1));
      return response({}, 404);
    });
    render(<RequestsPanel currentUser={keeper} />);
    fireEvent.click(await screen.findByRole("button", { name: "发放" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("超过每日限量，需特批");
  });

  it("已发放申请可签收并刷新为已签收", async () => {
    let received = false;
    const issued = makeRequest(6, "issued", { note: "待签收申请" });
    const done = makeRequest(6, "received", { note: "待签收申请", signed_by: member.id });
    mockFetch((url, init) => {
      if (url.startsWith("/api/v1/reagents")) return response(page([reagent], 1));
      if (url.endsWith("/receive") && init?.method === "POST") {
        received = true;
        return response(done);
      }
      if (url.startsWith("/api/v1/requests")) {
        return response(page([received ? done : issued], 1));
      }
      return response({}, 404);
    });
    render(<RequestsPanel currentUser={member} />);
    const receiveButton = await screen.findByRole("button", { name: "签收" });
    fireEvent.click(receiveButton);
    expect(await screen.findByText("已签收")).toBeInTheDocument();
    expect(received).toBe(true);
  });
});
