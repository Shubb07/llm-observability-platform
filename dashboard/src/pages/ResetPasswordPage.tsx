import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { resetPassword } from "../api/auth";
import { extractErrorMessage } from "../utils/errorUtils";
import BrandIcon from "../components/BrandIcon";
import PasswordInput from "../components/PasswordInput";

export default function ResetPasswordPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => resetPassword(token, password),
  });

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setValidationError(null);

    if (password !== confirmPassword) {
      setValidationError("Passwords do not match.");
      return;
    }
    if (password.length < 8) {
      setValidationError("Password must be at least 8 characters.");
      return;
    }

    mutation.mutate();
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-brand">
          <div className="auth-brand-icon">
            <BrandIcon size={22} />
          </div>
          <h1>LLM Observability</h1>
          <p>Choose a new password</p>
        </div>

        {!token ? (
          <p className="form-error" role="alert">
            This reset link is missing its token. Request a new one from the{" "}
            <Link to="/forgot-password">forgot password</Link> page.
          </p>
        ) : mutation.isSuccess ? (
          <>
            <p className="text-muted" style={{ fontSize: "14px", lineHeight: 1.5, marginBottom: "16px" }}>
              Your password has been reset.
            </p>
            <button className="btn btn-primary" onClick={() => navigate("/login")}>
              Sign in
            </button>
          </>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="form-group">
              <div className="form-field">
                <label className="form-label" htmlFor="reset-password">
                  New password
                </label>
                <PasswordInput
                  id="reset-password"
                  placeholder="Min. 8 characters"
                  value={password}
                  onChange={setPassword}
                  disabled={mutation.isPending}
                  required
                  autoComplete="new-password"
                  autoFocus
                />
              </div>

              <div className="form-field">
                <label className="form-label" htmlFor="reset-confirm-password">
                  Confirm new password
                </label>
                <PasswordInput
                  id="reset-confirm-password"
                  placeholder="••••••••"
                  value={confirmPassword}
                  onChange={setConfirmPassword}
                  disabled={mutation.isPending}
                  required
                  autoComplete="new-password"
                />
              </div>
            </div>

            {validationError && (
              <p className="form-error" role="alert">
                {validationError}
              </p>
            )}
            {mutation.isError && (
              <p className="form-error" role="alert">
                {extractErrorMessage(mutation.error)} It may have expired &mdash; request a
                new link from the <Link to="/forgot-password">forgot password</Link> page.
              </p>
            )}

            <button
              type="submit"
              className="btn btn-primary"
              disabled={mutation.isPending}
              style={{ marginTop: "8px" }}
            >
              {mutation.isPending ? "Resetting…" : "Reset password"}
            </button>
          </form>
        )}

        <p className="auth-footer">
          <Link to="/login">Back to sign in</Link>
        </p>
      </div>
    </div>
  );
}
