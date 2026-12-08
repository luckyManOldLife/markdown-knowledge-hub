"use client";

import {
  Activity,
  CheckCircle2,
  Cpu,
  Database,
  Gauge,
  ListFilter,
  MessageSquare,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useState } from "react";
import type {
  AIModelProbeResult,
  AIModelProviderStatus,
  AIModelsStatus,
  AIProviderName,
} from "../../../lib/api";

const providers: Array<{
  provider: AIProviderName;
  label: string;
  role: string;
  index: string;
  icon: typeof Cpu;
}> = [
  {
    provider: "embedding",
    label: "Embedding",
    role: "向量检索",
    index: "01",
    icon: Database,
  },
  {
    provider: "rerank",
    label: "Rerank",
    role: "相关性排序",
    index: "02",
    icon: ListFilter,
  },
  {
    provider: "chat",
    label: "Chat",
    role: "回答生成",
    index: "03",
    icon: MessageSquare,
  },
];

const statusLabels: Record<AIModelProbeResult["status"], string> = {
  ok: "正常",
  unconfigured: "未配置",
  failed: "失败",
};

export default function ModelOperationsPanel() {
  const [status, setStatus] = useState<AIModelsStatus | null>(null);
  const [statusError, setStatusError] = useState("");
  const [loadingStatus, setLoadingStatus] = useState(false);
  const [probes, setProbes] = useState<
    Partial<Record<AIProviderName, AIModelProbeResult>>
  >({});
  const [probeErrors, setProbeErrors] = useState<
    Partial<Record<AIProviderName, string>>
  >({});
  const [runningProbe, setRunningProbe] = useState<AIProviderName | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  async function refreshStatus() {
    setLoadingStatus(true);
    setStatusError("");
    try {
      const response = await fetch("/api/ai/models/status", {
        cache: "no-store",
      });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      setStatus((await response.json()) as AIModelsStatus);
      setLastUpdated(new Date());
    } catch {
      setStatus(null);
      setStatusError("模型状态不可用");
    } finally {
      setLoadingStatus(false);
    }
  }

  async function runProbe(provider: AIProviderName) {
    setRunningProbe(provider);
    setProbeErrors((current) => ({ ...current, [provider]: "" }));
    try {
      const response = await fetch("/api/ai/probe/" + provider, {
        method: "POST",
      });
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      const result = (await response.json()) as AIModelProbeResult;
      setProbes((current) => ({ ...current, [provider]: result }));
    } catch {
      setProbeErrors((current) => ({
        ...current,
        [provider]: "探测请求失败",
      }));
    } finally {
      setRunningProbe(null);
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => void refreshStatus(), 0);
    return () => window.clearTimeout(timer);
  }, []);

  const providerStatus = new Map<AIProviderName, AIModelProviderStatus>(
    status?.providers.map((item) => [item.provider, item]) ?? [],
  );
  const configuredCount =
    status?.providers.filter((provider) => provider.configured).length ?? 0;
  const healthyCount =
    Object.values(probes).filter((probe) => probe?.healthy).length;
  const statusLabel = statusError
    ? "连接失败"
    : status
      ? status.configured
        ? "全部就绪"
        : "部分配置"
      : "读取中";

  return (
    <div className="models-console">
      <section className="models-overview" aria-label="Model status overview">
        <div className="models-overview-main">
          <div className="models-overview-icon">
            <Cpu aria-hidden="true" size={21} />
          </div>
          <div>
            <p className="models-overview-label">SYSTEM STATUS</p>
            <div className="models-overview-state">
              <span
                className={
                  "status-dot " +
                  (statusError
                    ? "is-danger"
                    : status?.configured
                      ? "is-success"
                      : "is-warning")
                }
              />
              <h2>{statusLabel}</h2>
            </div>
            <p className="models-overview-subtitle">
              {statusError
                ? "无法读取后端模型状态"
                : lastUpdated
                  ? "最近更新 " +
                    lastUpdated.toLocaleTimeString("zh-CN", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })
                  : "正在读取模型配置"}
            </p>
          </div>
        </div>

        <dl className="models-overview-metrics">
          <div>
            <dt>已配置</dt>
            <dd>{status ? configuredCount + "/3" : "--"}</dd>
          </div>
          <div>
            <dt>已探测</dt>
            <dd>{Object.keys(probes).length + "/3"}</dd>
          </div>
          <div>
            <dt>探测通过</dt>
            <dd>{healthyCount}</dd>
          </div>
        </dl>

        <div className="models-overview-actions">
          <span className="models-safe-note">
            <ShieldCheck aria-hidden="true" size={14} />
            合成文本探测
          </span>
          <button
            aria-label="Refresh model status"
            className="models-refresh-button"
            disabled={loadingStatus}
            onClick={() => void refreshStatus()}
            title="刷新模型状态"
            type="button"
          >
            <RefreshCw aria-hidden="true" size={15} />
            <span>{loadingStatus ? "刷新中" : "刷新状态"}</span>
          </button>
        </div>
      </section>

      <section className="models-providers-section" aria-label="AI providers">
        <div className="models-section-heading">
          <div>
            <p className="eyebrow">PROVIDER HEALTH</p>
            <h2>能力状态</h2>
          </div>
          <p>3 PROVIDERS</p>
        </div>

        <div className="model-provider-grid">
        {providers.map((definition) => {
          const item = providerStatus.get(definition.provider);
          const probe = probes[definition.provider];
          const probeError = probeErrors[definition.provider];
          const configured = item?.configured === true;
          const running = runningProbe === definition.provider;
          const healthClass = probe?.healthy
            ? "is-healthy"
            : probe
              ? "is-failed"
              : !status
                ? "is-loading"
                : configured
                ? "is-ready"
                : "is-partial";

          return (
            <article
              className={
                "model-provider-card provider-" + definition.provider
              }
              key={definition.provider}
            >
              <div className="model-provider-topline">
                <div className="model-provider-identity">
                  <div className="model-provider-icon">
                    <definition.icon aria-hidden="true" size={18} />
                  </div>
                  <div>
                    <span className="model-provider-index">
                      {definition.index}
                    </span>
                    <h3>{definition.label}</h3>
                    <p>{definition.role}</p>
                  </div>
                </div>
                <span className={"model-health-pill " + healthClass}>
                  {probe ? (
                    probe.healthy ? (
                      <CheckCircle2 aria-hidden="true" size={14} />
                    ) : (
                      <ShieldAlert aria-hidden="true" size={14} />
                    )
                  ) : (
                    <Activity aria-hidden="true" size={14} />
                  )}
                  {probe
                    ? statusLabels[probe.status]
                    : !status
                      ? "读取中"
                      : configured
                        ? "已配置"
                        : "未配置"}
                </span>
              </div>

              <dl className="model-detail-list">
                <div>
                  <dt>模型</dt>
                  <dd className="model-value">
                    {item?.model ?? probe?.model ?? "未设置"}
                  </dd>
                </div>
                {definition.provider === "embedding" && (
                  <div>
                    <dt>向量维度</dt>
                    <dd>{item?.dimensions ?? probe?.dimensions ?? "未设置"}</dd>
                  </div>
                )}
                {definition.provider === "chat" && (
                  <div>
                    <dt>推理强度</dt>
                    <dd>
                      {item?.reasoning_effort ??
                        probe?.reasoning_effort ??
                        "未设置"}
                    </dd>
                  </div>
                )}
                <div>
                  <dt>最近延迟</dt>
                  <dd>
                    {probe?.latency_ms != null
                      ? probe.latency_ms + " ms"
                      : "未运行"}
                  </dd>
                </div>
                <div>
                  <dt>Token</dt>
                  <dd>{probe?.total_tokens ?? "未记录"}</dd>
                </div>
                <div>
                  <dt>异常</dt>
                  <dd className={probe?.error_type || probeError ? "has-error" : ""}>
                    {probe?.error_type ?? probeError ?? "无"}
                  </dd>
                </div>
              </dl>

              {probe?.healthy && (
                <div className="model-probe-success">
                  <Gauge aria-hidden="true" size={14} />
                  <span>健康探测通过</span>
                  <strong>{probe.latency_ms ?? "--"} ms</strong>
                </div>
              )}

              <div className="model-card-actions">
                <button
                  className="secondary-button model-probe-button"
                  disabled={runningProbe !== null}
                  onClick={() => void runProbe(definition.provider)}
                  type="button"
                >
                  <RefreshCw aria-hidden="true" size={15} />
                  {running ? "探测中" : "运行探测"}
                </button>
              </div>
            </article>
          );
        })}
        </div>
      </section>
    </div>
  );
}
