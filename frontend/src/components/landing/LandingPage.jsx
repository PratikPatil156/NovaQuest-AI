import { useEffect, useState } from 'react';
import { warmUpBackend } from '../../services/apiClient';
import '../../styles/landing.css';

const STEPS = [
  {
    num: '01',
    title: 'Upload docs',
    description: 'Drop in PDF, TXT or MD files.',
    tag: 'pypdfium2',
  },
  {
    num: '02',
    title: 'Hybrid retrieval',
    description: 'Semantic search and BM25, merged for the best match.',
    tag: 'pgvector + BM25',
  },
  {
    num: '03',
    title: 'Streamed, grounded answer',
    description: 'Answers stream live, using only your files.',
    tag: 'Groq · SSE',
  },
];

const FEATURES = [
  {
    pill: 'EN · HI · Hinglish',
    title: 'Multilingual Q&A',
    description:
      'Ask in English, Hindi or Hinglish. Answers come only from your files, and NovaQuest says "not found" when the answer isn\'t there.',
  },
  {
    pill: 'Retrieval',
    title: 'Hybrid RRF search',
    description:
      '384-dim pgvector similarity and BM25 keyword scoring, merged with Reciprocal Rank Fusion, so acronyms and filenames still match.',
  },
  {
    pill: 'Streaming',
    title: 'Real-time streaming',
    description:
      'Answers stream word by word over SSE, with Markdown headings, code blocks and tables.',
  },
  {
    pill: 'Security',
    title: 'Private workspaces',
    description:
      'Every user gets an isolated knowledge base. Passwords are hashed with bcrypt and sessions use JWT.',
  },
  {
    pill: 'Auth',
    title: 'Email OTP security',
    description:
      'A 6-digit code, sent through Brevo, is required for signup and password reset.',
  },
  {
    pill: 'Responsive',
    title: 'Mobile drawer UI',
    description:
      'The document list slides into a drawer on small screens, so chat keeps the full width.',
  },
];

const FAQS = [
  {
    question: 'Which file types can I upload?',
    answer: 'PDF, TXT and Markdown files.',
  },
  {
    question: 'Which languages can I ask in?',
    answer: 'English, Hindi and Hinglish.',
  },
  {
    question: "What if the answer isn't in my documents?",
    answer: "NovaQuest says it couldn't find one instead of guessing.",
  },
  {
    question: 'Are my documents private?',
    answer: 'Yes. Every user gets an isolated workspace.',
  },
  {
    question: 'Can I see how an answer was produced?',
    answer: 'Every answer cites its source file and page.',
  },
];

const MOCK_ROWS = [
  { type: 'Permanent', period: '60 days', source: 'hr_policy.pdf · p.4' },
  { type: 'Probation', period: '15 days', source: 'hr_policy.pdf · p.6' },
  { type: 'Contract', period: '30 days', source: 'offer_terms.md' },
];

export default function LandingPage({ onSignIn, onGetStarted }) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    warmUpBackend();
  }, []);

  const handleNavClick = (id) => {
    setMobileMenuOpen(false);
    const target = document.getElementById(id);
    if (target) {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div className="landing-page">
      <header className="landing-navbar">
        <div className="landing-nav-inner">
          <a
            href="#top"
            className="landing-brand"
            onClick={(e) => {
              e.preventDefault();
              handleNavClick('top');
            }}
          >
            <span className="landing-brand-white">NovaQuest</span>{' '}
            <span className="landing-brand-mint">AI</span>
          </a>

          <nav className="landing-nav-links" aria-label="Primary navigation">
            <a href="#features" onClick={(e) => { e.preventDefault(); handleNavClick('features'); }}>
              Features
            </a>
            <a href="#how-it-works" onClick={(e) => { e.preventDefault(); handleNavClick('how-it-works'); }}>
              How it works
            </a>
            <a href="#faq" onClick={(e) => { e.preventDefault(); handleNavClick('faq'); }}>
              FAQ
            </a>
            <button type="button" className="landing-btn-outline landing-nav-btn" onClick={onSignIn}>
              Sign in
            </button>
            <button type="button" className="landing-btn-mint landing-nav-btn" onClick={onGetStarted}>
              Get started
            </button>
          </nav>

          <div className="landing-nav-mobile-actions">
            <button type="button" className="landing-btn-outline landing-nav-btn-sm" onClick={onSignIn}>
              Sign in
            </button>
            <button type="button" className="landing-btn-mint landing-nav-btn-sm" onClick={onGetStarted}>
              Get started
            </button>
            <button
              type="button"
              className="landing-burger-btn"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileMenuOpen}
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                {mobileMenuOpen ? (
                  <>
                    <line x1="18" y1="6" x2="6" y2="18" />
                    <line x1="6" y1="6" x2="18" y2="18" />
                  </>
                ) : (
                  <>
                    <line x1="3" y1="7" x2="21" y2="7" />
                    <line x1="3" y1="12" x2="21" y2="12" />
                    <line x1="3" y1="17" x2="21" y2="17" />
                  </>
                )}
              </svg>
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <div className="landing-mobile-dropdown">
            <a href="#features" onClick={(e) => { e.preventDefault(); handleNavClick('features'); }}>
              Features
            </a>
            <a href="#how-it-works" onClick={(e) => { e.preventDefault(); handleNavClick('how-it-works'); }}>
              How it works
            </a>
            <a href="#faq" onClick={(e) => { e.preventDefault(); handleNavClick('faq'); }}>
              FAQ
            </a>
          </div>
        )}
      </header>

      <main className="landing-main" id="top">
        <section className="landing-hero">
          <div className="landing-hero-copy">
            <div className="landing-status-pill">
              Hybrid vector + BM25 · Live token streaming
            </div>

            <h1>
              Ask your
              <br />
              documents.
              <span className="landing-hero-mint">
                Get grounded
                <br />
                answers.
              </span>
            </h1>

            <p className="landing-hero-subtitle">
              Upload PDFs, text and Markdown, then ask in English, Hindi or Hinglish. Every answer comes from your files, or NovaQuest says it couldn&apos;t find one.
            </p>

            <div className="landing-hero-actions">
              <button type="button" className="landing-btn-mint landing-btn-lg" onClick={onGetStarted}>
                Get started free
              </button>
              <a
                href="#how-it-works"
                className="landing-btn-ghost landing-btn-lg"
                onClick={(e) => {
                  e.preventDefault();
                  handleNavClick('how-it-works');
                }}
              >
                See how it works
              </a>
            </div>
          </div>

          <div className="landing-hero-mockup" aria-label="NovaQuest AI chat preview">
            <div className="landing-mockup-card">
              <div className="landing-mockup-header">
                <span className="landing-mockup-title">NovaQuest · Knowledge Retrieval Terminal</span>
                <span className="landing-mockup-status">
                  <span className="landing-mockup-dot" />
                  streaming
                </span>
              </div>

              <div className="landing-mockup-body">
                <div className="landing-mockup-query-row">
                  <div className="landing-mockup-query">
                    What is the notice period in this policy? Show it in a table.
                  </div>
                </div>

                <div className="landing-mockup-answer">
                  <p className="landing-mockup-answer-lead">Notice period policy ke hisaab se:</p>
                  <div className="landing-mockup-table-wrap">
                    <table className="landing-mockup-table">
                      <thead>
                        <tr>
                          <th>Employee type</th>
                          <th>Notice period</th>
                          <th>Source</th>
                        </tr>
                      </thead>
                      <tbody>
                        {MOCK_ROWS.map((row) => (
                          <tr key={row.type}>
                            <td>{row.type}</td>
                            <td>{row.period}</td>
                            <td className="landing-mockup-source">{row.source}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="landing-section" id="how-it-works">
          <h2 className="landing-section-title">From upload to answer in three steps</h2>
          <div className="landing-steps-grid">
            {STEPS.map((step) => (
              <article key={step.num} className="landing-card landing-step-card">
                <span className="landing-step-num">{step.num}</span>
                <h3>{step.title}</h3>
                <p>{step.description}</p>
                <div className="landing-card-tag-row">
                  <span className="landing-pill-tag">{step.tag}</span>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="landing-section" id="features">
          <h2 className="landing-section-title">Built for answers you can trust</h2>
          <div className="landing-features-grid">
            {FEATURES.map((feature) => (
              <article key={feature.title} className="landing-card landing-feature-card">
                <span className="landing-pill-tag">{feature.pill}</span>
                <h3>{feature.title}</h3>
                <p>{feature.description}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="landing-section landing-faq-section" id="faq">
          <h2 className="landing-section-title landing-faq-heading">Questions, answered</h2>
          <div className="landing-faq-list">
            {FAQS.map((item) => (
              <div key={item.question} className="landing-faq-item">
                <h3>{item.question}</h3>
                <p>{item.answer}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="landing-cta-section">
          <div className="landing-cta-card">
            <h2>Put your documents to work</h2>
            <p>Create a private workspace and ask your first question in minutes.</p>
            <div className="landing-cta-actions">
              <button type="button" className="landing-btn-mint landing-btn-lg" onClick={onGetStarted}>
                Get started free
              </button>
              <button type="button" className="landing-btn-outline landing-btn-lg" onClick={onSignIn}>
                Sign in
              </button>
            </div>
          </div>
        </section>
      </main>

      <footer className="landing-footer">
        <div className="landing-footer-inner">
          <div className="landing-brand">
            <span className="landing-brand-white">NovaQuest</span>{' '}
            <span className="landing-brand-mint">AI</span>
          </div>
          <p className="landing-footer-copy">© 2026 NovaQuest AI · Knowledge Retrieval Terminal</p>
        </div>
      </footer>
    </div>
  );
}
