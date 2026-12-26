// The stepped slabs and brise-soleil draw on São Paulo's modernist apartment blocks.
const line = "#334e52",
  paper = "#fbfaf7";
function Tower({
  x,
  y,
  width,
  floors,
  depth = 13,
  style = 0,
}: {
  x: number;
  y: number;
  width: number;
  floors: number;
  depth?: number;
  style?: number;
}) {
  const h = 204 - y,
    step = h / floors;
  return (
    <g
      transform={`translate(${x} ${y})`}
      stroke={line}
      strokeWidth=".95"
      strokeLinejoin="round"
    >
      <path
        d={`M4 0v-5h${width / 2}v5M10 -5v-8h${width / 4}v8M14 -13v-8`}
        fill={paper}
      />
      <path
        d={`M0 0l${depth} -4h${width}l-${depth} 4M${width} 0l${depth} -4v${h}l-${depth} 4Z`}
        fill="#c2d3cc"
      />
      <rect width={width} height={h} fill={style === 2 ? "#eef0e9" : paper} />
      {Array.from({ length: floors }, (_, i) => (
        <g key={i} transform={`translate(0 ${step * i})`}>
          <path
            d={`M${width + 3} 1l${depth - 6} -2v${step - 4}l-${depth - 6} 2Z`}
            fill={i % 3 ? "#688382" : paper}
            strokeWidth=".7"
          />
          {Array.from({ length: style === 1 ? 5 : 4 }, (_, j) => {
            const w = (width - 6) / (style === 1 ? 5 : 4);
            return (
              <g key={j}>
                <rect
                  x={3 + j * w}
                  y={1.6}
                  width={w - 2}
                  height={step - 3}
                  fill={
                    (i * 5 + j) % 7 === 0
                      ? "#52716d"
                      : (i + j) % 3
                        ? "#d0dad4"
                        : paper
                  }
                  strokeWidth=".65"
                />
                <path
                  d={`M${3 + j * w + w * 0.45} 2v${step - 3}`}
                  strokeWidth=".65"
                />
              </g>
            );
          })}
          {style !== 1 && (
            <>
              <path
                d={`M-2 ${step - 5}h${width + 4}v4h-${width + 4}Z`}
                fill={paper}
                strokeWidth=".75"
              />
              <path
                d={`M-3 ${step - 1}h${width + 5}l${depth} -4`}
                fill="none"
                strokeWidth="1.25"
              />
              {i % 3 !== 1 && (
                <path
                  d={`M${i % 2 ? 2 : width - 16} ${step - 5}q0 -4 4 -3q2 -6 6 0q5 -2 5 3`}
                  fill="#73a389"
                  strokeWidth=".7"
                />
              )}
            </>
          )}
        </g>
      ))}
      {style === 1 && (
        <>
          {[0, 0.2, 0.4, 0.6, 0.8, 1].map((k) => (
            <rect
              key={k}
              x={width * k - 1}
              width="2"
              height={h}
              fill={paper}
              strokeWidth=".65"
            />
          ))}
        </>
      )}
      {style === 2 && (
        <rect x={width * 0.58} y="-2" width="6" height={h} fill={paper} />
      )}
      <path d={`M-2 0h${width + 4}l${depth} -4`} fill="none" strokeWidth="2" />
    </g>
  );
}
function Tree({ x, h, i }: { x: number; h: number; i: number }) {
  return (
    <g
      transform={`translate(${x},204) scale(${h / 48})`}
      stroke="#315a4b"
      strokeWidth=".95"
      strokeLinejoin="round"
    >
      <path
        d="M0 -11Q-9 -8 -11 -14Q-20 -12 -19 -21Q-27 -26 -19 -32Q-20 -39 -13 -39Q-13 -45 -6 -44Q-2 -52 5 -46Q12 -47 13 -39Q22 -41 20 -32Q26 -25 19 -21Q20 -13 11 -15Q9 -8 0 -11Z"
        fill={["#93b59c", "#d3dfc5", "#b8d1b1", "#64937d"][i % 4]}
      />
      <path
        d="M0 0v-38M0 -20l-10 -11M0 -23l12 -10M0 -15l9 -5M-14 -21l3 3m-6 -11l3 4M5 -40l3 2M8 -27l3 -2"
        fill="none"
      />
    </g>
  );
}
export default function Skyline() {
  return (
    <svg className="skyline" viewBox="0 0 600 210" aria-hidden="true">
      <defs>
        <linearGradient id="fade">
          <stop stopColor="white" stopOpacity="0" />
          <stop offset=".16" stopColor="white" />
          <stop offset=".84" stopColor="white" />
          <stop offset="1" stopColor="white" stopOpacity="0" />
        </linearGradient>
        <mask id="edges">
          <rect width="600" height="210" fill="url(#fade)" />
        </mask>
      </defs>
      <g mask="url(#edges)">
        <g fill="#ebeee7" stroke="#b9c9c0" strokeWidth=".8">
          {Array.from({ length: 23 }, (_, i) => {
            const y =
              195 -
              (95 - Math.abs(i - 11) * 6) * (0.6 + Math.sin(i * 7) ** 2 * 0.8);
            return (
              <g key={i}>
                <path d={`M${i * 26} 204V${y}h5v-5h14v5h9V204`} />
                {Array.from({ length: 6 }, (_, j) => (
                  <path
                    key={j}
                    d={`M${i * 26 + 4} ${y + 7 + j * 7}h20`}
                    strokeDasharray="3 2"
                  />
                ))}
              </g>
            );
          })}
        </g>
        <g stroke="#95aca4" fill="none" strokeLinecap="round">
          <path d="M67 120h38m-50 4h96m-76 -4q6 -10 13 -5q3 -17 17 -10q8 -8 15 4q12 -3 15 10h34M390 83h64m-52 -5q8 -11 16 -7q5 -13 16 -7q4 3 5 9q8 -4 14 5h19m-89 0h12M228 50q5 -1 9 4q2 -6 8 -6m109 -8q6 -2 9 3q3 -5 8 -4" />
        </g>
        <Tower x={110} y={147} width={38} floors={5} style={1} />
        <Tower x={154} y={110} width={45} floors={8} />
        <Tower x={224} y={86} width={55} floors={10} style={1} />
        <Tower x={388} y={106} width={48} floors={8} style={2} />
        <Tower x={459} y={146} width={39} floors={5} style={1} />
        <Tower x={272} y={70} width={64} floors={10} depth={17} style={2} />
        <Tower x={343} y={133} width={40} floors={6} style={1} />
        <Tower x={195} y={153} width={46} floors={4} />
        {[
          16, 45, 69, 89, 123, 143, 168, 202, 230, 266, 297, 318, 352, 380, 406,
          431, 470, 491, 513, 539, 567, 590,
        ].map((x, i) => (
          <Tree
            key={i}
            x={x}
            i={i}
            h={
              [
                21, 32, 39, 46, 28, 43, 22, 28, 46, 31, 19, 25, 44, 30, 23, 48,
                37, 23, 48, 35, 28, 20,
              ][i]
            }
          />
        ))}
        <path d="M0 204h600" stroke={line} strokeWidth="1.3" />
        <path
          d="M300 51C294 44 281 31 281 20a19 19 0 1 1 38 0c0 11-13 24-19 31"
          fill="#13765b"
          stroke={paper}
          strokeWidth="2"
        />
        <circle cx="300" cy="20" r="7" fill={paper} />
      </g>
    </svg>
  );
}
