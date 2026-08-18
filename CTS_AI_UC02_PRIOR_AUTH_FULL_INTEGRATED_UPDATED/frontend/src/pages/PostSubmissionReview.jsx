import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { AlertCircle, Loader2, ArrowLeft, CheckCircle2, MessageSquare, FileText } from "lucide-react";
import api from "../services/api";

export default function PostSubmissionReview() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [authorization, setAuthorization] = useState(null);
  const [reviews, setReviews] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [successMessage, setSuccessMessage] = useState("");
  const [formData, setFormData] = useState({
    final_review_notes: "",
    recommended_action: "APPROVE",
  });

  useEffect(() => {
    const fetchData = async () => {
      if (!id) {
        setError("No authorization ID provided");
        setLoading(false);
        return;
      }

      try {
        setLoading(true);
        setError(null);

        // Fetch authorization
        const authData = await api.authorization.get(id);
        setAuthorization(authData);

        // Fetch reviews if available
        try {
          const reviewQueue = await api.review.queue();
          const matchingReviews = reviewQueue.filter(r => r.authorization_id === id);
          setReviews(matchingReviews);
        } catch (err) {
          console.log("Could not fetch reviews:", err);
        }
      } catch (err) {
        console.error("Failed to fetch data:", err);
        setError(err.message || "Failed to load data.");
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, [id]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    
    if (!formData.final_review_notes.trim()) {
      setError("Please provide final review notes");
      return;
    }

    setSubmitting(true);
    setError(null);

    try {
      // Submit final review
      await api.authorization.create({
        ...authorization,
        final_review: formData,
      });

      setSuccessMessage("Final review submitted successfully!");
      setTimeout(() => {
        navigate("/requests", { state: { message: "Final review submitted" } });
      }, 2000);
    } catch (err) {
      console.error("Failed to submit review:", err);
      setError(err.message || "Failed to submit review. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-[1500px] p-6">
        <div className="flex items-center justify-center min-h-[400px]">
          <div className="flex flex-col items-center gap-2">
            <Loader2 className="h-8 w-8 animate-spin text-primary" />
            <p className="text-sm text-text-secondary">Loading authorization...</p>
          </div>
        </div>
      </div>
    );
  }

  if (error && !authorization) {
    return (
      <div className="mx-auto w-full max-w-[1500px] p-6">
        <button
          onClick={() => navigate(-1)}
          className="mb-6 flex items-center gap-2 text-primary hover:text-primary/80 text-sm font-medium"
        >
          <ArrowLeft size={16} />
          Go Back
        </button>
        <div className="p-6 bg-danger/10 border border-danger/30 rounded-lg flex items-start gap-3">
          <AlertCircle className="text-danger mt-0.5 flex-shrink-0" size={20} />
          <div>
            <p className="text-sm font-semibold text-danger">Error</p>
            <p className="text-sm text-danger/80 mt-1">{error}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[1500px]">
      <button
        onClick={() => navigate(-1)}
        className="mb-6 flex items-center gap-2 text-primary hover:text-primary/80 text-sm font-medium"
      >
        <ArrowLeft size={16} />
        Go Back
      </button>

      <div className="mb-7">
        <div className="flex items-start gap-3">
          <div className="mt-1 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <CheckCircle2 size={21} />
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-text-primary">
              Post-Submission Review
            </h1>
            <p className="mt-1 text-sm text-text-secondary">
              Final review for authorization {authorization?.id}
            </p>
          </div>
        </div>
      </div>

      {error && (
        <div className="mb-6 p-4 bg-danger/10 border border-danger/30 rounded-lg flex items-start gap-3">
          <AlertCircle className="text-danger mt-0.5 flex-shrink-0" size={20} />
          <div className="flex-1">
            <p className="text-sm font-semibold text-danger">Error</p>
            <p className="text-sm text-danger/80 mt-1">{error}</p>
          </div>
        </div>
      )}

      {successMessage && (
        <div className="mb-6 p-4 bg-success/10 border border-success/30 rounded-lg flex items-center gap-3">
          <CheckCircle2 className="text-success flex-shrink-0" size={20} />
          <p className="text-sm font-medium text-success">{successMessage}</p>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Authorization Summary */}
        <div className="lg:col-span-1">
          <div className="rounded-2xl border border-border bg-surface shadow-card p-6">
            <h2 className="text-lg font-semibold text-text-primary mb-4">Summary</h2>
            <div className="space-y-4">
              <div>
                <p className="text-xs font-medium text-text-secondary mb-1">Request ID</p>
                <p className="text-sm font-semibold text-text-primary">{authorization?.id}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-text-secondary mb-1">Patient Name</p>
                <p className="text-sm font-semibold text-text-primary">{authorization?.patient?.patient_name || "N/A"}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-text-secondary mb-1">Diagnosis</p>
                <p className="text-sm font-semibold text-text-primary">{authorization?.clinical?.diagnosis || "N/A"}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-text-secondary mb-1">Service</p>
                <p className="text-sm font-semibold text-text-primary">{authorization?.service?.service_name || "N/A"}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-text-secondary mb-1">Current Decision</p>
                <p className="text-sm font-semibold text-text-primary">{authorization?.decision || "Pending"}</p>
              </div>
            </div>
          </div>

          {/* Previous Reviews */}
          {reviews.length > 0 && (
            <div className="mt-6 rounded-2xl border border-border bg-surface shadow-card p-6">
              <h3 className="text-lg font-semibold text-text-primary mb-4">
                {reviews.length} Review(s)
              </h3>
              <div className="space-y-3">
                {reviews.map((review, index) => (
                  <div key={index} className="p-3 bg-input rounded-lg">
                    <div className="flex items-center gap-2 mb-1">
                      <MessageSquare size={14} className="text-text-secondary" />
                      <p className="text-xs font-medium text-text-secondary">
                        Reviewer: {review.assigned_to}
                      </p>
                    </div>
                    <p className="text-xs text-text-primary line-clamp-2">{review.notes}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Review Form */}
        <div className="lg:col-span-2">
          <form onSubmit={handleSubmit} className="rounded-2xl border border-border bg-surface shadow-card p-6 space-y-6">
            <div>
              <label className="block text-sm font-medium text-text-primary mb-2">
                Final Review Notes *
              </label>
              <textarea
                value={formData.final_review_notes}
                onChange={(e) =>
                  setFormData({ ...formData, final_review_notes: e.target.value })
                }
                placeholder="Provide comprehensive final review notes, including clinical assessment, policy compliance, and recommendation rationale..."
                rows={10}
                className="w-full rounded-lg border border-border bg-input px-3 py-2 text-sm text-text-primary placeholder-text-tertiary focus:outline-none focus:ring-2 focus:ring-primary/50"
              />
              <p className="text-xs text-text-secondary mt-1">
                {formData.final_review_notes.length}/5000 characters
              </p>
            </div>

            <div>
              <label className="block text-sm font-medium text-text-primary mb-2">
                Recommended Action
              </label>
              <select
                value={formData.recommended_action}
                onChange={(e) =>
                  setFormData({ ...formData, recommended_action: e.target.value })
                }
                className="w-full rounded-lg border border-border bg-input px-3 py-2 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-primary/50"
              >
                <option value="APPROVE">Approve</option>
                <option value="PEND_FOR_NURSE_REVIEW">Pend for Nurse Review</option>
                <option value="REQUEST_MORE_INFORMATION">Request More Information</option>
                <option value="DENY">Deny</option>
              </select>
            </div>

            <div className="p-4 bg-info/10 border border-info/30 rounded-lg">
              <div className="flex gap-3">
                <FileText size={18} className="text-info flex-shrink-0 mt-0.5" />
                <div className="text-sm text-info">
                  <p className="font-medium mb-1">Review Guidelines</p>
                  <ul className="text-xs space-y-1 opacity-90">
                    <li>• Summarize all clinical findings and evidence</li>
                    <li>• Confirm policy compliance status</li>
                    <li>• Document any overrides or exceptions</li>
                    <li>• Provide clear rationale for recommendation</li>
                  </ul>
                </div>
              </div>
            </div>

            <div className="flex gap-3 justify-end">
              <button
                type="button"
                onClick={() => navigate(-1)}
                className="px-4 py-2 text-sm font-medium text-text-primary border border-border rounded-lg hover:bg-input transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="flex items-center gap-2 px-4 py-2 bg-primary text-white text-sm font-medium rounded-lg hover:bg-primary/90 disabled:opacity-50 transition-colors"
              >
                {submitting ? (
                  <>
                    <Loader2 size={16} className="animate-spin" />
                    Submitting...
                  </>
                ) : (
                  <>
                    <CheckCircle2 size={16} />
                    Submit Final Review
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}