/** Sign-in, for whichever role is signing in.
 *
 * One form for admins and students alike. The role is not asked for and not
 * guessed: the credentials buy a token, `/auth/me/` says who it belongs to, and
 * the shell follows that answer. Choosing the wrong "I am a..." button is
 * therefore not a mistake a student can make.
 */

import { useState } from "react";
import { useSession } from "../auth/sessionContext";

export function LoginScreen() {
  const { signIn, busy, error } = useSession();
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    await signIn(phone, password);
  };

  return (
    <main className="signin">
      <form onSubmit={submit} className="signin-card">
        <h1>STCL</h1>
        <p className="muted">Student Commute and Logistics</p>

        <label htmlFor="phone">Phone number</label>
        <input
          id="phone"
          name="phone"
          type="tel"
          autoComplete="username"
          value={phone}
          onChange={(event) => setPhone(event.target.value)}
          placeholder="+919000000101"
          required
        />

        <label htmlFor="password">Password</label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}

        <button type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>

        <p className="muted footnote">
          Administrator accounts only. Students, drivers and guardians use the
          STCL mobile app.
        </p>
      </form>
    </main>
  );
}
