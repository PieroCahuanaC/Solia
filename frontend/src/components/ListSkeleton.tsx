interface ListSkeletonProps {
  rows?: number;
}

/** Single reusable skeleton matching 56px full-width list rows (no competing spinners). */
export function ListSkeleton({ rows = 4 }: ListSkeletonProps) {
  return (
    <div
      className="divide-y divide-[#E5E5E5] overflow-hidden rounded-xl border border-[#E5E5E5] bg-white"
      role="status"
      aria-label="Cargando"
    >
      {Array.from({ length: rows }).map((_, index) => (
        <div
          key={index}
          className="flex min-h-[60px] items-center justify-between gap-4 px-4 py-3"
        >
          <div className="min-w-0 flex-1 space-y-2">
            <div className="h-3.5 w-32 animate-pulse rounded bg-[#ECECE8]" />
            <div className="h-3 w-48 animate-pulse rounded bg-[#F2F2EE]" />
          </div>
          <div className="h-4 w-20 animate-pulse rounded bg-[#ECECE8]" />
        </div>
      ))}
    </div>
  );
}
