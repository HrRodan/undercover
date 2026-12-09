import { type SyntheticEvent, useState } from "react";

export interface LoginViewProps {
  errorMessage: string | null;
  isSubmitting: boolean;
  onSignIn: (email: string, password: string) => void;
}

export function LoginView({
  errorMessage,
  isSubmitting,
  onSignIn,
}: Readonly<LoginViewProps>) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!email.trim() || !password) return;
    onSignIn(email.trim(), password);
  };

  return (
    <div className="login-shell">
      <section className="panel login-card" aria-label="Handler Sign In">
        <div className="login-header">
          <h1 className="brand-title">UnderCover</h1>
          <p className="brand-subtitle">Claims Operations Platform</p>
        </div>

        <p className="compact-text">
          Sign in with your UnderCover claims handler email address and
          password.
        </p>

        {errorMessage ? (
          <div role="alert" className="error-banner">
            {errorMessage}
          </div>
        ) : null}

        <form className="login-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="login-email" className="meta-label">
              Email address
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="username"
              required
              className="text-input"
              placeholder="dana.whitfield@undercover.example"
              value={email}
              disabled={isSubmitting}
              onChange={(e) => {
                setEmail(e.target.value);
              }}
            />
          </div>

          <div className="form-field">
            <label htmlFor="login-password" className="meta-label">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              className="text-input"
              placeholder="Enter handler password"
              value={password}
              disabled={isSubmitting}
              onChange={(e) => {
                setPassword(e.target.value);
              }}
            />
          </div>

          <button
            type="submit"
            className="btn-primary login-submit-btn"
            disabled={isSubmitting || !email.trim() || !password}
          >
            {isSubmitting ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </section>
    </div>
  );
}
