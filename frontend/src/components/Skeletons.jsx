import React from "react";

export function MessageSkeletonList() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "16px" }} aria-label="Loading messages">
      {[1, 2, 3].map((i) => (
        <div key={i} className="skeleton-card">
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <div className="skeleton-box" style={{ width: "34px", height: "34px", borderRadius: "50%" }} />
            <div className="skeleton-box" style={{ width: "140px", height: "14px" }} />
          </div>
          <div className="skeleton-box" style={{ width: "100%", height: "44px" }} />
          <div className="skeleton-box" style={{ width: "75%", height: "16px" }} />
        </div>
      ))}
    </div>
  );
}

export function MemberSkeletonList() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
      {[1, 2].map((i) => (
        <div key={i} className="skeleton-box" style={{ width: "100%", height: "38px" }} />
      ))}
    </div>
  );
}
