import { ChevronLeft } from "lucide-react";
import { Link } from "react-router-dom";

// Ported verbatim from docs/architecture-overview.html (desktop diagram). The
// SVG geometry, text, and class names match that file so the rendering is
// identical; styling lives in styles.css under `.architecture-page` and reuses
// the same --cp-* theme tokens.
export function ArchitecturePage() {
  return (
    <main className="architecture-page">
      <div className="detail-topbar">
        <Link className="icon-text-button back-button" to="/">
          <ChevronLeft aria-hidden="true" size={17} /> Back to call
        </Link>
      </div>

      <header className="architecture-header">
        <h1>Real-Time Voice Agent Architecture</h1>
        <p className="subtitle">
          The customer can call by phone or use the web experience. Both routes connect to the voice
          backend, which coordinates the conversation, tools, session state, and data access.
        </p>
      </header>

      <section className="diagram-shell" aria-label="Connected high-level architecture diagram">
        <svg
          className="desktop-diagram"
          viewBox="0 0 1280 1000"
          role="img"
          aria-labelledby="diagram-title diagram-description"
        >
          <title id="diagram-title">Connected real-time voice agent architecture</title>
          <desc id="diagram-description">
            A customer uses a phone or web application. Phone calls pass through Azure Communication
            Services. Both routes connect to the voice backend. The backend connects directly to Azure
            Voice Live, with an Azure Speech plus gpt-4o alternate mode, plus Azure Managed Redis, Azure
            Cosmos DB for MongoDB vCore for account records, and Azure AI Search for product information.
            Azure Voice Live uses the byom-azure-openai-realtime profile to connect to an Azure AI Foundry
            account that hosts the gpt-realtime-2.1 deployment. The account also hosts the gpt-4o cascade
            chat model and text-embedding-3-large embeddings; the embeddings populate the product catalog
            index.
          </desc>
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path className="arrowhead" d="M 0 0 L 10 5 L 0 10 z" />
            </marker>
          </defs>

          <text className="section-label" x="32" y="34">CUSTOMER CHANNELS</text>
          <text className="section-label" x="32" y="548">DIRECT BACKEND CONNECTIONS</text>

          <path className="connection-trunk" d="M 640 118 V 154" />
          <path className="connection" d="M 640 154 H 245 V 190" markerEnd="url(#arrow)" />
          <path className="connection" d="M 640 154 H 1035 V 190" markerEnd="url(#arrow)" />
          <text className="edge-label" x="656" y="143">uses</text>

          <path className="connection" d="M 245 290 V 375" markerEnd="url(#arrow)" />
          <text className="edge-label" x="260" y="338">phone call</text>

          <path className="connection" d="M 360 430 H 500" markerEnd="url(#arrow)" />
          <text className="edge-label" x="382" y="416">live audio</text>

          <path className="connection" d="M 1035 290 V 320 H 710 V 350" markerEnd="url(#arrow)" />
          <text className="edge-label" x="809" y="309">session API + live events</text>

          <path className="connection-trunk" d="M 640 505 V 600 H 1060" />
          <path className="connection-trunk" d="M 640 600 H 170" />
          <text className="edge-label" x="660" y="580">service and data connections</text>
          <path className="connection" d="M 170 600 V 665" markerEnd="url(#arrow)" />
          <path className="connection" d="M 430 600 V 665" markerEnd="url(#arrow)" />
          <path className="connection" d="M 720 600 V 665" markerEnd="url(#arrow)" />
          <path className="connection" d="M 1060 600 V 665" markerEnd="url(#arrow)" />

          <g className="node customer">
            <rect x="510" y="30" width="260" height="88" rx="10" />
            <text className="node-category" x="640" y="53" textAnchor="middle">PERSON</text>
            <text className="node-title" x="640" y="78" textAnchor="middle">Customer</text>
            <text className="node-copy" x="640" y="100" textAnchor="middle">Calls or follows the session online</text>
          </g>

          <g className="node channel">
            <rect x="130" y="190" width="230" height="100" rx="10" />
            <text className="node-category" x="245" y="216" textAnchor="middle">VOICE CHANNEL</text>
            <text className="node-title" x="245" y="244" textAnchor="middle">Customer Phone</text>
            <text className="node-copy" x="245" y="267" textAnchor="middle">PSTN / mobile call</text>
          </g>

          <g className="node channel">
            <rect x="920" y="190" width="230" height="100" rx="10" />
            <text className="node-category" x="1035" y="216" textAnchor="middle">DIGITAL CHANNEL</text>
            <text className="node-title" x="1035" y="244" textAnchor="middle">Web Experience</text>
            <text className="node-copy" x="1035" y="267" textAnchor="middle">React session workspace</text>
          </g>

          <g className="node channel">
            <rect x="130" y="375" width="230" height="110" rx="10" />
            <text className="node-category" x="245" y="401" textAnchor="middle">TELEPHONY</text>
            <text className="node-title" x="245" y="427" textAnchor="middle">Azure Communication</text>
            <text className="node-title" x="245" y="448" textAnchor="middle">Services</text>
            <text className="node-copy" x="245" y="470" textAnchor="middle">Call control + audio WebSocket</text>
          </g>

          <g className="node core">
            <rect x="500" y="350" width="280" height="155" rx="10" />
            <text className="node-category" x="640" y="380" textAnchor="middle">ORCHESTRATOR</text>
            <text className="node-title" x="640" y="411" textAnchor="middle">Voice Backend</text>
            <text className="node-copy" x="640" y="438" textAnchor="middle">FastAPI + agent framework</text>
            <text className="node-copy" x="640" y="459" textAnchor="middle">Voice Live + Speech Cascade</text>
            <text className="node-copy" x="640" y="480" textAnchor="middle">Runs tools and controls data access</text>
          </g>

          <g className="node service">
            <rect x="50" y="665" width="240" height="140" rx="10" />
            <text className="node-category" x="170" y="693" textAnchor="middle">AI SERVICE</text>
            <text className="node-title" x="170" y="722" textAnchor="middle">Azure Voice Live</text>
            <text className="node-copy" x="170" y="748" textAnchor="middle">Managed realtime speech</text>
            <text className="node-copy" x="170" y="768" textAnchor="middle">orchestration service</text>
          </g>

          <g className="node">
            <rect x="335" y="665" width="190" height="140" rx="10" />
            <text className="node-category" x="430" y="693" textAnchor="middle">STATE CACHE</text>
            <text className="node-title" x="430" y="722" textAnchor="middle">Managed Redis</text>
            <text className="node-copy" x="430" y="748" textAnchor="middle">Session, account reference,</text>
            <text className="node-copy" x="430" y="768" textAnchor="middle">and conversation state</text>
          </g>

          <g className="node account-store">
            <rect x="570" y="665" width="300" height="140" rx="10" />
            <text className="account-label" x="720" y="691" textAnchor="middle">ACCOUNT INFORMATION</text>
            <text className="node-title" x="720" y="722" textAnchor="middle">Azure Cosmos DB</text>
            <text className="node-copy" x="720" y="744" textAnchor="middle">for MongoDB vCore</text>
            <text className="node-copy" x="720" y="768" textAnchor="middle">Customers, cards, transactions, fees, referrals</text>
          </g>

          <g className="node product-store">
            <rect x="920" y="665" width="280" height="140" rx="10" />
            <text className="product-label" x="1060" y="691" textAnchor="middle">PRODUCT INFORMATION</text>
            <text className="node-title" x="1060" y="722" textAnchor="middle">Azure AI Search</text>
            <text className="node-copy" x="1060" y="748" textAnchor="middle">Commercial card and product</text>
            <text className="node-copy" x="1060" y="768" textAnchor="middle">catalog index</text>
          </g>

          <path className="connection" d="M 170 805 V 850" markerEnd="url(#arrow)" />
          <text className="edge-label" x="186" y="835">BYOM: gpt-realtime-2.1</text>

          <path className="connection" d="M 290 912 H 1060 V 807" markerEnd="url(#arrow)" />
          <text className="edge-label" x="600" y="903">embeds catalog</text>

          <g className="node service">
            <rect x="50" y="850" width="240" height="140" rx="10" />
            <text className="node-category" x="170" y="878" textAnchor="middle">MODEL HOST</text>
            <text className="node-title" x="170" y="906" textAnchor="middle">Azure AI Foundry</text>
            <text className="node-copy" x="170" y="930" textAnchor="middle">gpt-realtime-2.1 realtime</text>
            <text className="node-copy" x="170" y="950" textAnchor="middle">gpt-4o cascade chat</text>
            <text className="node-copy" x="170" y="970" textAnchor="middle">text-embedding-3-large embeddings</text>
          </g>
        </svg>

        <div className="legend" aria-label="Diagram legend">
          <span className="legend-item"><span className="swatch customer" />Customer channel</span>
          <span className="legend-item"><span className="swatch core" />Voice backend</span>
          <span className="legend-item"><span className="swatch service" />AI service</span>
          <span className="legend-item"><span className="swatch account" />Account information</span>
          <span className="legend-item"><span className="swatch product" />Product information</span>
        </div>
      </section>

      <p className="data-note">
        <strong>Data boundary:</strong>{" "}
        <span className="account-text">Customer account records</span> are stored in Azure Cosmos DB for
        MongoDB vCore; Azure Managed Redis holds only the active session state and account reference.{" "}
        <span className="product-text">Product information</span> is stored in the Azure AI Search catalog
        index. Customer account data is never placed in the product search index.
      </p>
    </main>
  );
}
