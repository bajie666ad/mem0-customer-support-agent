"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  deleteCustomerMemory,
  getAdminCustomerDetail,
  getAdminCustomers,
} from "@/lib/api";
import type {
  AdminCustomerDetail,
  AdminCustomerSummary,
  CustomerMemory,
} from "@/lib/types";

const CATEGORY_STYLES: Record<
  CustomerMemory["category"],
  { label: string; badge: string }
> = {
  preference: {
    label: "偏好",
    badge: "bg-blue-50 text-blue-700 border-blue-200",
  },
  environment: {
    label: "环境",
    badge: "bg-purple-50 text-purple-700 border-purple-200",
  },
  history: {
    label: "历史",
    badge: "bg-amber-50 text-amber-700 border-amber-200",
  },
  risk: {
    label: "风险",
    badge: "bg-red-50 text-red-700 border-red-200",
  },
  general: {
    label: "通用",
    badge: "bg-gray-100 text-gray-700 border-gray-200",
  },
};

function statusBadge(status: string | null) {
  if (status === "escalated") return "bg-red-50 text-red-700 border-red-200";
  if (status === "resolved") return "bg-green-50 text-green-700 border-green-200";
  return "bg-gray-100 text-gray-700 border-gray-200";
}

export default function AdminPage() {
  const [customers, setCustomers] = useState<AdminCustomerSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminCustomerDetail | null>(null);
  const [search, setSearch] = useState("");
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadCustomers = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    try {
      const list = await getAdminCustomers();
      setCustomers(list);
      setSelectedId((prev) => prev ?? list[0]?.id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载客户列表失败");
    } finally {
      setLoadingList(false);
    }
  }, []);

  const loadDetail = useCallback(async (id: string) => {
    setLoadingDetail(true);
    setError(null);
    try {
      const data = await getAdminCustomerDetail(id);
      setDetail(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载客户详情失败");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  useEffect(() => {
    if (selectedId) {
      loadDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [selectedId, loadDetail]);

  const filteredCustomers = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return customers;
    return customers.filter(
      (c) =>
        c.identifiers.some((id) => id.toLowerCase().includes(q)) ||
        (c.name ?? "").toLowerCase().includes(q),
    );
  }, [customers, search]);

  const handleDeleteMemory = async (memoryId: string) => {
    setDeletingId(memoryId);
    try {
      await deleteCustomerMemory(memoryId);
      setDetail((prev) =>
        prev
          ? { ...prev, memories: prev.memories.filter((m) => m.id !== memoryId) }
          : prev,
      );
      setCustomers((prev) =>
        prev.map((c) =>
          c.id === selectedId
            ? { ...c, memory_count: Math.max(0, c.memory_count - 1) }
            : c,
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除记忆失败");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-gray-50 px-4 py-8">
      <div className="mx-auto max-w-6xl">
        <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-gray-900">
              内部客服工作台
            </h1>
            <p className="mt-1 text-sm text-gray-500">
              查看客户 AI 长期记忆画像、历史工单与对话记录（支持人工删除纠偏）
            </p>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => {
                loadCustomers();
                if (selectedId) loadDetail(selectedId);
              }}
              className="rounded-md border border-gray-300 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50"
            >
              刷新数据
            </button>
            <Link
              href="/"
              className="rounded-md bg-gray-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-gray-800"
            >
              返回客户对话端
            </Link>
          </div>
        </header>

        {error && (
          <div className="mb-4 rounded-md border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">
            {error}
          </div>
        )}

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[320px_1fr]">
          {/* 左侧：客户列表 */}
          <section className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="按邮箱 / 手机号搜索客户..."
              className="mb-3 w-full rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-gray-900 focus:outline-none"
            />
            {loadingList ? (
              <p className="text-sm text-gray-500">加载客户中...</p>
            ) : filteredCustomers.length === 0 ? (
              <p className="text-sm text-gray-500">暂无匹配客户</p>
            ) : (
              <ul className="flex max-h-[70vh] flex-col gap-2 overflow-y-auto">
                {filteredCustomers.map((c) => {
                  const active = c.id === selectedId;
                  return (
                    <li key={c.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(c.id)}
                        className={`w-full rounded-md border p-3 text-left transition ${
                          active
                            ? "border-gray-900 bg-gray-50"
                            : "border-gray-100 hover:border-gray-300"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-sm font-medium text-gray-900">
                            {c.identifiers[0] ?? c.id.slice(0, 8)}
                          </span>
                          {c.latest_status && (
                            <span
                              className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-medium ${statusBadge(c.latest_status)}`}
                            >
                              {c.latest_status}
                            </span>
                          )}
                        </div>
                        <div className="mt-1.5 flex items-center gap-3 text-xs text-gray-500">
                          <span>记忆 {c.memory_count}</span>
                          <span>工单 {c.ticket_count}</span>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {/* 右侧：选中客户的记忆、工单与消息 */}
          <section className="flex flex-col gap-6">
            {!selectedId ? (
              <div className="rounded-lg border border-gray-200 bg-white p-8 text-center text-sm text-gray-500">
                请在左侧选择一个客户查看详情
              </div>
            ) : loadingDetail || !detail ? (
              <div className="rounded-lg border border-gray-200 bg-white p-8 text-center text-sm text-gray-500">
                正在加载客户档案...
              </div>
            ) : (
              <>
                {/* 长期记忆卡片 */}
                <div className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
                  <div className="mb-3 flex items-center justify-between">
                    <h2 className="text-base font-semibold text-gray-900">
                      AI 长期记忆画像（{detail.memories.length}）
                    </h2>
                    <span className="text-xs text-gray-500">
                      {detail.identifiers.map((i) => i.identifier_value).join(" · ")}
                    </span>
                  </div>
                  {detail.memories.length === 0 ? (
                    <p className="text-sm text-gray-500">
                      该客户暂无沉淀的长期记忆。
                    </p>
                  ) : (
                    <ul className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {detail.memories.map((m) => {
                        const style =
                          CATEGORY_STYLES[m.category] ?? CATEGORY_STYLES.general;
                        return (
                          <li
                            key={m.id}
                            className="flex items-start justify-between gap-2 rounded-md border border-gray-100 bg-gray-50 p-3 text-sm"
                          >
                            <div className="min-w-0 flex-1">
                              <span
                                className={`mb-1 inline-block rounded border px-1.5 py-0.5 text-[11px] font-medium ${style.badge}`}
                              >
                                {style.label}
                              </span>
                              <p className="break-words text-gray-800">
                                {m.memory}
                              </p>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleDeleteMemory(m.id)}
                              disabled={deletingId === m.id}
                              className="shrink-0 rounded px-1.5 py-0.5 text-xs text-gray-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                              title="删除此记忆"
                            >
                              {deletingId === m.id ? "..." : "删除"}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>

                {/* 历史工单 */}
                <div className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
                  <h2 className="mb-3 text-base font-semibold text-gray-900">
                    历史工单（{detail.tickets.length}）
                  </h2>
                  {detail.tickets.length === 0 ? (
                    <p className="text-sm text-gray-500">暂无工单记录。</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-gray-200 text-gray-500">
                          <tr>
                            <th className="py-2 pr-3">状态</th>
                            <th className="py-2 pr-3">分类</th>
                            <th className="py-2 pr-3">渠道</th>
                            <th className="py-2 pr-3">转人工原因</th>
                            <th className="py-2">创建时间</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-100">
                          {detail.tickets.map((t) => (
                            <tr key={t.id}>
                              <td className="py-2 pr-3">
                                <span
                                  className={`rounded border px-1.5 py-0.5 font-medium ${statusBadge(t.status)}`}
                                >
                                  {t.status}
                                </span>
                              </td>
                              <td className="py-2 pr-3 text-gray-700">{t.category}</td>
                              <td className="py-2 pr-3 text-gray-700">{t.channel}</td>
                              <td className="py-2 pr-3 text-gray-600">
                                {t.escalation_reason ?? "-"}
                              </td>
                              <td className="py-2 text-gray-500">
                                {new Date(t.created_at).toLocaleString()}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {/* 最近对话消息 */}
                <div className="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
                  <h2 className="mb-3 text-base font-semibold text-gray-900">
                    最近对话记录（{detail.messages.length}）
                  </h2>
                  {detail.messages.length === 0 ? (
                    <p className="text-sm text-gray-500">暂无对话消息。</p>
                  ) : (
                    <ul className="flex max-h-96 flex-col gap-2.5 overflow-y-auto">
                      {detail.messages.map((msg) => (
                        <li
                          key={msg.id}
                          className={`rounded-md border p-3 text-xs ${
                            msg.direction === "inbound"
                              ? "border-blue-100 bg-blue-50/50"
                              : "border-gray-100 bg-gray-50"
                          }`}
                        >
                          <div className="mb-1 flex items-center justify-between text-gray-500">
                            <span className="font-medium text-gray-700">
                              {msg.direction === "inbound" ? "客户" : "AI 客服"} ·{" "}
                              {msg.channel}
                            </span>
                            <span>
                              {new Date(msg.created_at).toLocaleString()}
                            </span>
                          </div>
                          <p className="whitespace-pre-wrap leading-relaxed text-gray-800">
                            {msg.content}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
