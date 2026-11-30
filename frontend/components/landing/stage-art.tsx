/**
 * Stage pictures (inline SVG, no network). Used three ways:
 * - phones: inside <MobileStageArt>, which plays each stage's CSS animation when it scrolls into view
 *   (the seed bobs, roots draw, the sprout rises, petals open, buyers circle, fruit ripens, the ring draws, the
 *   crate slides in);
 * - desktops without WebGL and while the 3D scene loads: shown as is;
 * - prefers-reduced-motion: the global rule in globals.css stops every animation, so these are static images.
 * The `sa-*` classes are the animation hooks (globals.css, "landing: phone animations").
 * Illustration only: no audit data. A few buyers light up at the fruit stage and the score ring is a full circle.
 */
const STEM = "#4d7c0f";
const LEAF = "#65a30d";
const SEED = "#9a6b4a";
const WOOD = "#c9a47e";
const WOOD_D = "#a47c56";
const GREY = "#a8a29e";
const LIT_BUYERS = 3;

function Cherries({ y = 0, ripen = false }: { y?: number; ripen?: boolean }) {
  return (
    <g transform={`translate(0 ${y})`}>
      <path className="sa-draw" pathLength={1} d="M120 52 C112 80 98 100 92 128 M120 52 C130 82 146 98 152 120" fill="none" stroke={STEM} strokeWidth="4" strokeLinecap="round" />
      <path className="sa-pop" d="M120 52 C138 34 162 34 176 44 C160 58 138 60 120 52Z" fill={LEAF} />
      <g className={ripen ? "sa-fruit sa-ripen" : "sa-fruit"}>
        <circle cx="90" cy="148" r="24" />
        <circle cx="154" cy="140" r="24" />
      </g>
      <circle cx="82" cy="140" r="6" fill="#fff" opacity=".35" />
      <circle cx="146" cy="132" r="6" fill="#fff" opacity=".35" />
    </g>
  );
}

function Dots({ cy = 112, r = 92, judged = false }: { cy?: number; r?: number; judged?: boolean }) {
  return (
    <g className={judged ? "sa-judge" : "sa-orbit"} style={{ transformOrigin: `120px ${cy}px` }}>
      {Array.from({ length: 8 }, (_, i) => {
        const a = (i / 8) * Math.PI * 2 - Math.PI / 2;
        const hit = judged && i < LIT_BUYERS;
        const rr = judged ? (hit ? r - 14 : r + 6) : r;
        return <circle key={i} className={hit ? "sa-hit" : undefined} cx={120 + Math.cos(a) * rr} cy={cy + Math.sin(a) * rr * 0.62} r={hit ? 7 : 6}
                       fill={hit ? "var(--primary)" : GREY} opacity={judged && !hit ? 0.55 : 1} style={{ animationDelay: `${i * 60}ms` }} />;
      })}
    </g>
  );
}

export function StageArt({ stage, className = "" }: { stage: number; className?: string }) {
  const R = 92;
  return (
    <svg viewBox="0 0 240 240" className={className} role="img" aria-label={LABELS[stage]} data-stage-art={stage}>
      <ellipse cx="120" cy="222" rx="70" ry="7" fill="currentColor" opacity=".07" />
      {stage === 0 && (
        <g className="sa-bob">
          <ellipse cx="120" cy="150" rx="30" ry="38" fill={SEED} />
          <path d="M120 114 C110 136 110 166 120 186" fill="none" stroke="#7a4f33" strokeWidth="2.5" opacity=".6" />
          <ellipse cx="110" cy="136" rx="7" ry="11" fill="#fff" opacity=".25" />
          <text className="sa-pulse" x="120" y="80" textAnchor="middle" fontSize="38" fontFamily="serif" fill="var(--primary)">?</text>
        </g>
      )}
      {stage === 1 && (
        <g>
          <path className="sa-draw sa-late" pathLength={1} d="M120 96 C118 70 124 56 120 40" fill="none" stroke={STEM} strokeWidth="4" strokeLinecap="round" />
          <path className="sa-pop sa-later" d="M120 58 C134 46 150 48 158 54 C146 64 132 64 120 58Z" fill={LEAF} />
          <ellipse cx="120" cy="112" rx="22" ry="27" fill={SEED} />
          {[-62, -24, 24, 62].map((dx, i) => (
            <g key={i}>
              <path className="sa-draw" pathLength={1} style={{ animationDelay: `${i * 90}ms` }}
                    d={`M120 134 C${120 + dx * 0.3} 160 ${120 + dx * 0.8} 176 ${120 + dx} 204`} fill="none" stroke={SEED} strokeWidth="3" strokeLinecap="round" />
              <circle className="sa-pop sa-late" cx={120 + dx} cy="206" r="6" fill="var(--primary)" />
            </g>
          ))}
        </g>
      )}
      {stage === 2 && (
        <g>
          <path className="sa-draw" pathLength={1} d="M120 214 C116 170 124 140 120 112" fill="none" stroke={STEM} strokeWidth="4" strokeLinecap="round" />
          <path className="sa-pop sa-late" d="M120 168 C100 152 84 156 76 164 C92 174 108 174 120 168Z" fill={LEAF} />
          <g className="sa-bloom">
            {Array.from({ length: 5 }, (_, i) => (
              <ellipse key={i} cx="120" cy="86" rx="15" ry="26" fill="#ffe4e6" stroke="#fda4af" strokeWidth="1.5"
                       transform={`rotate(${i * 72} 120 112)`} />
            ))}
            <circle cx="120" cy="112" r="10" fill="#facc15" />
          </g>
          <Dots />
        </g>
      )}
      {stage === 3 && (<g><Cherries y={6} ripen /><Dots cy={150} judged /></g>)}
      {stage === 4 && (
        <g>
          <circle cx="120" cy="124" r={R} fill="none" stroke={GREY} strokeOpacity=".35" strokeWidth="3" />
          <circle className="sa-draw sa-ring" pathLength={1} cx="120" cy="124" r={R} fill="none" stroke="var(--primary)" strokeWidth="8" strokeLinecap="round"
                  transform="rotate(-90 120 124)" />
          <g className="sa-glow"><Cherries y={-6} /></g>
        </g>
      )}
      {stage === 5 && (
        <g>
          <g className="sa-drop"><Cherries y={-10} /></g>
          <g className="sa-crate">
            <rect x="52" y="140" width="136" height="70" rx="4" fill={WOOD} />
            <rect x="52" y="172" width="136" height="6" fill={WOOD_D} />
            <rect x="52" y="140" width="10" height="70" fill={WOOD_D} />
            <rect x="178" y="140" width="10" height="70" fill={WOOD_D} />
          </g>
          <path className="sa-speed" d="M14 160 H40 M8 178 H36 M18 196 H42" stroke="currentColor" strokeOpacity=".3" strokeWidth="3" strokeLinecap="round" />
        </g>
      )}
    </svg>
  );
}

export const LABELS = [
  "A cherry seed: the seller's question",
  "Roots reaching four web data sources",
  "A blossom with eight AI buyers around it",
  "Two cherries; buyers that find the product light up",
  "Ripe cherries inside a score ring",
  "Cherries packed in a crate, shipping out",
];
