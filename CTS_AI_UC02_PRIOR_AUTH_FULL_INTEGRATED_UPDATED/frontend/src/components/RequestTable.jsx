import { useNavigate } from "react-router-dom";

function getStatus(request) {
  if (request.decision === "APPROVE") return { label: "Approved", className: "bg-success/10 text-success" };
  if (request.decision === "PEND_FOR_NURSE_REVIEW") return { label: "Pending", className: "bg-warning/10 text-warning" };
  if (request.decision === "REQUEST_MORE_INFORMATION") return { label: "More Info", className: "bg-danger/10 text-danger" };
  return { label: request.status || "Received", className: "bg-primary/10 text-primary" };
}

function patientName(request) { return request.patient?.patient_name || "Unknown"; }
function serviceName(request) { return request.service?.service_name || "N/A"; }

export default function RequestTable({ requests = [] }) {
  const navigate = useNavigate();
  if (!requests.length) return null;

  return <div className="overflow-x-auto rounded-xl border border-border bg-surface shadow-card"><table className="w-full min-w-[680px] border-collapse"><thead><tr className="border-b border-border">{["Request ID", "Patient", "Service", "Status"].map((head) => <th key={head} className="px-4 py-3 text-left text-[11px] font-bold uppercase tracking-wider text-text-secondary">{head}</th>)}</tr></thead><tbody>{requests.map((request) => { const status = getStatus(request); return <tr key={request.id} onClick={() => navigate(`/authorization/${request.id}`)} className="cursor-pointer border-b border-border last:border-b-0 hover:bg-surface-secondary transition"><td className="px-4 py-4 text-sm font-semibold text-text-primary">{String(request.id).slice(0, 8)}...</td><td className="px-4 py-4 text-sm text-text-primary">{patientName(request)}</td><td className="px-4 py-4 text-sm text-text-secondary">{serviceName(request)}</td><td className="px-4 py-4"><span className={`rounded-full px-3 py-1 text-xs font-bold ${status.className}`}>{status.label}</span></td></tr>; })}</tbody></table></div>;
}
