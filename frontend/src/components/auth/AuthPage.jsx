import { useState, useEffect } from 'react';
import { authApi, warmUpBackend } from '../../services/apiClient';
import PasswordField from './PasswordField';

export default function AuthPage({ onAuthSuccess, initialMode = 'signin', onBackToHome }) {
  const [mode, setMode] = useState(initialMode); // 'signin' | 'signup' | 'forgot'
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [otpSent, setOtpSent] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const isSignUp = mode === 'signup';
  const isForgot = mode === 'forgot';

  useEffect(() => {
    warmUpBackend();
  }, []);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setShowPassword(false);
    setOtp('');
    setOtpSent(false);
    setError('');
    setSuccessMsg('');
  };

  const requestOtp = async () => {
    const cleanEmail = email.trim().toLowerCase();
    if (isSignUp) {
      await authApi.sendRegisterOtp({ name: name.trim(), email: cleanEmail, password });
      setSuccessMsg(`Verification code sent to ${cleanEmail}`);
    } else {
      await authApi.forgotPassword(cleanEmail);
      setPassword('');
      setSuccessMsg(`Reset code sent to ${cleanEmail}`);
    }
    setOtpSent(true);
    setOtp('');
  };

  const validateBeforeSubmit = () => {
    if (!email.trim()) return 'Please enter your email address.';
    if (isSignUp && !otpSent) {
      if (name.trim().length < 2) return 'Full name must be at least 2 characters.';
      if (password.length < 8) return 'Password must be at least 8 characters.';
    } else if ((isSignUp || isForgot) && otpSent) {
      if (otp.trim().length !== 6) return `Please enter the 6-digit ${isForgot ? 'reset' : 'verification'} code.`;
      if (isForgot && password.length < 8) return 'New password must be at least 8 characters.';
    } else if (!isForgot && !password) {
      return 'Please enter your password.';
    }
    return '';
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');

    const validationError = validateBeforeSubmit();
    if (validationError) {
      setError(validationError);
      return;
    }

    setIsSubmitting(true);
    try {
      if ((isSignUp || isForgot) && !otpSent) {
        await requestOtp();
        return;
      }

      if (isForgot && otpSent) {
        await authApi.resetPassword({
          email: email.trim(),
          otp: otp.trim(),
          new_password: password,
        });
        switchMode('signin');
        setPassword('');
        setSuccessMsg('Password updated successfully. Sign in with your new password.');
        return;
      }

      const data = isSignUp
        ? await authApi.register({ name: name.trim(), email: email.trim(), password, otp: otp.trim() })
        : await authApi.login({ email: email.trim(), password });

      onAuthSuccess(data.access_token, data.user);
    } catch (err) {
      setError(err.message || 'Unable to reach the backend server.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResendOtp = async () => {
    setError('');
    setSuccessMsg('');
    setIsSubmitting(true);
    try {
      await requestOtp();
    } catch (err) {
      setError(err.message || 'Unable to resend OTP. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const headerTitle = isForgot
    ? (otpSent ? 'Set new password' : 'Reset your password')
    : isSignUp
      ? (otpSent ? 'Verify your email' : 'Create your account')
      : 'Welcome back';

  const headerSubtitle = isForgot
    ? (otpSent ? 'Enter the 6-digit code sent to your email' : 'We will send a 6-digit OTP to your email')
    : isSignUp
      ? (otpSent ? 'Enter the 6-digit verification code from your inbox' : 'Your files stay private to you')
      : 'Sign in to access your documents';

  const submitLabel = isSubmitting
    ? 'Please wait...'
    : isForgot
      ? (otpSent ? 'Reset password' : 'Send reset OTP')
      : isSignUp
        ? (otpSent ? 'Verify & Sign up' : 'Sign up')
        : 'Sign in';

  return (
    <div className="auth-layout">
      <section className="auth-hero-panel">
        <div
          className="auth-brand"
          onClick={onBackToHome}
          role={onBackToHome ? 'button' : undefined}
          tabIndex={onBackToHome ? 0 : undefined}
          onKeyDown={onBackToHome ? (e) => { if (e.key === 'Enter' || e.key === ' ') onBackToHome(); } : undefined}
          style={onBackToHome ? { cursor: 'pointer' } : undefined}
        >
          <span className="auth-brand-white">NovaQuest</span>{' '}
          <span className="auth-brand-accent">AI</span>
        </div>

        <div className="auth-hero-copy">
          <h1>
            Ask your documents.
            <span className="auth-hero-accent">Get grounded answers.</span>
          </h1>
          <p>Upload PDF, TXT or MD files and ask questions about them.</p>
        </div>

        <div className="auth-hero-footer">Knowledge Deck</div>
      </section>

      <section className="auth-form-panel">
        <div className="auth-form-container">
          {onBackToHome && (
            <button
              type="button"
              className="auth-back-btn"
              onClick={onBackToHome}
              disabled={isSubmitting}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="19" y1="12" x2="5" y2="12" />
                <polyline points="12 19 5 12 12 5" />
              </svg>
              Back to home
            </button>
          )}
          <div className="auth-form-header">
            <h2>{headerTitle}</h2>
            <p>{headerSubtitle}</p>
          </div>

          {error && <div className="auth-error-banner" role="alert">{error}</div>}
          {successMsg && <div className="auth-success-banner" role="status">{successMsg}</div>}

          <form className="auth-form" onSubmit={handleSubmit}>
            {isSignUp && !otpSent && (
              <div className="auth-field">
                <label htmlFor="auth-name">Full name</label>
                <input
                  id="auth-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Your name"
                  autoComplete="name"
                  disabled={isSubmitting}
                />
              </div>
            )}

            {!((isSignUp || isForgot) && otpSent) && (
              <div className="auth-field">
                <label htmlFor="auth-email">Email</label>
                <input
                  id="auth-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@example.com"
                  autoComplete="email"
                  disabled={isSubmitting}
                />
              </div>
            )}

            {(isSignUp || isForgot) && otpSent && (
              <div className="auth-field">
                <div className="auth-label-row">
                  <label htmlFor="auth-otp">6-digit OTP code</label>
                  <button
                    type="button"
                    className="auth-inline-link"
                    onClick={handleResendOtp}
                    disabled={isSubmitting}
                  >
                    Resend code
                  </button>
                </div>
                <input
                  id="auth-otp"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  className="auth-otp-input"
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  placeholder="000000"
                  autoComplete="one-time-code"
                  disabled={isSubmitting}
                />
              </div>
            )}

            {((!isForgot && !(isSignUp && otpSent)) || (isForgot && otpSent)) && (
              <PasswordField
                label={isForgot ? 'New password' : 'Password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={isSignUp || isForgot ? 'At least 8 characters' : 'Enter your password'}
                autoComplete={isSignUp || isForgot ? 'new-password' : 'current-password'}
                disabled={isSubmitting}
                showPassword={showPassword}
                onToggleVisibility={() => setShowPassword((prev) => !prev)}
                rightAction={
                  mode === 'signin' ? (
                    <button
                      type="button"
                      className="auth-inline-link"
                      onClick={() => switchMode('forgot')}
                      disabled={isSubmitting}
                    >
                      Forgot password?
                    </button>
                  ) : null
                }
              />
            )}

            <button type="submit" className="auth-primary-btn" disabled={isSubmitting}>
              {submitLabel}
            </button>

            {otpSent && (isSignUp || isForgot) && (
              <button
                type="button"
                className="auth-secondary-btn"
                onClick={() => {
                  setOtpSent(false);
                  setOtp('');
                  setError('');
                  setSuccessMsg('');
                }}
                disabled={isSubmitting}
              >
                Back
              </button>
            )}
          </form>

          <div className="auth-switch-row">
            {isForgot ? (
              <>
                Remembered your password?{' '}
                <button type="button" className="auth-switch-link" onClick={() => switchMode('signin')} disabled={isSubmitting}>
                  Sign in
                </button>
              </>
            ) : isSignUp ? (
              <>
                Already have an account?{' '}
                <button type="button" className="auth-switch-link" onClick={() => switchMode('signin')} disabled={isSubmitting}>
                  Sign in
                </button>
              </>
            ) : (
              <>
                New here?{' '}
                <button type="button" className="auth-switch-link" onClick={() => switchMode('signup')} disabled={isSubmitting}>
                  Create an account
                </button>
              </>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
