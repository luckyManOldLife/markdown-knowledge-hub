import ModelOperationsPanel from "./model-operations-panel";

export const dynamic = "force-dynamic";

export default function ModelOperationsPage() {
  return (
    <section className="models-page">
      <div className="models-hero">
        <div>
          <p className="eyebrow">AI OPERATIONS / SETTINGS</p>
          <h1>模型服务</h1>
          <p className="models-hero-copy">连接与健康状态</p>
        </div>
        <div className="models-hero-mark" aria-hidden="true">
          <span>MODEL</span>
          <strong>OPS</strong>
        </div>
      </div>
      <ModelOperationsPanel />
    </section>
  );
}
