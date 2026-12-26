interface Props {
  size?: 'sm' | 'md' | 'lg'
  showTagline?: boolean
}

export function TwiggyLogo({ size = 'md', showTagline = false }: Props) {
  const iconBox =
    size === 'lg' ? 'h-12 w-12 rounded-2xl' : size === 'sm' ? 'h-8 w-8 rounded-xl' : 'h-10 w-10 rounded-xl'
  const svgSize = size === 'lg' ? 26 : size === 'sm' ? 18 : 22
  const wordClass =
    size === 'lg'
      ? 'text-3xl tracking-tight'
      : size === 'sm'
        ? 'text-xl tracking-tight'
        : 'text-2xl tracking-tight'

  return (
    <div className="inline-flex items-center gap-2.5 select-none">
      <div
        className={`relative flex shrink-0 items-center justify-center shadow-md ${iconBox}`}
        style={{
          background: 'linear-gradient(135deg, #E23744 0%, #F97316 100%)',
          boxShadow: '0 8px 20px -6px rgba(226, 55, 68, 0.55)',
        }}
      >
        {/* Minimalist geometric culinary cloche + AI spark + location notch */}
        <svg
          width={svgSize}
          height={svgSize}
          viewBox="0 0 28 28"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          aria-hidden="true"
        >
          {/* Cloche dome */}
          <path
            d="M5.5 18.5C5.5 13.8056 9.30558 10 14 10C18.6944 10 22.5 13.8056 22.5 18.5"
            stroke="#FFFFFF"
            strokeWidth="2.1"
            strokeLinecap="round"
          />
          {/* Serving tray base */}
          <path
            d="M4 21.25H24"
            stroke="#FFFFFF"
            strokeWidth="2.1"
            strokeLinecap="round"
          />
          {/* 4-point Genie star crest */}
          <path
            d="M14 3.5L15.1 6.4L18 7.5L15.1 8.6L14 11.5L12.9 8.6L10 7.5L12.9 6.4L14 3.5Z"
            fill="#FFFFFF"
          />
        </svg>
      </div>

      <div className="leading-none">
        <div className="flex items-baseline gap-1.5">
          <span
            className={`font-black italic lowercase ${wordClass}`}
            style={{
              fontFamily: '"Manrope", Inter, system-ui, sans-serif',
              letterSpacing: '-0.045em',
            }}
          >
            twiggy
          </span>
          <span className="tg-pill-accent rounded-full px-2 py-0.5 text-[9px] font-bold uppercase tracking-widest not-italic">
            Genie
          </span>
        </div>
        {showTagline && (
          <div className="tg-muted mt-1 text-[11px] font-medium">
            Discover &amp; order safely in seconds
          </div>
        )}
      </div>
    </div>
  )
}
