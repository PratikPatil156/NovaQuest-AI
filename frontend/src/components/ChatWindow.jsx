import { useState, useEffect, useRef } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export default function ChatWindow({ 
  messages, 
  onSend, 
  isLoading, 
  onLoadSample, 
  hasDocs,
  onDeleteMessage,
  onClearMessages
}) {
  const [input, setInput] = useState('');
  const scrollRef = useRef(null);
  const prevMessageCountRef = useRef(0);

  // Auto-scroll to bottom only on initial load, new messages, or when loading starts (not on delete)
  useEffect(() => {
    const addedMessages = messages.length > prevMessageCountRef.current;
    prevMessageCountRef.current = messages.length;

    if ((addedMessages || isLoading) && scrollRef.current) {
      // Use requestAnimationFrame to ensure scroll happens after layout rendering
      requestAnimationFrame(() => {
        if (scrollRef.current) {
          scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
      });
    }
  }, [messages, isLoading]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!input.trim() || isLoading) return;
    onSend(input.trim());
    setInput('');
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  return (
    <main className="main-workspace">
      {/* Top Navigation Workspace Header */}
      <header className="workspace-header">
        <div className="header-left">
          <div className="header-icon-badge" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
              <polyline points="14 2 14 8 20 8"></polyline>
              <line x1="8" y1="13" x2="16" y2="13"></line>
              <line x1="8" y1="17" x2="13" y2="17"></line>
            </svg>
          </div>
          <div className="header-text">
            <h2>Ask your documents</h2>
          </div>
        </div>

        <div className="header-actions">
          {messages.length > 0 && onClearMessages && (
            <button 
              className="clear-chat-btn" 
              onClick={onClearMessages}
              title="Clear all chat history"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <polyline points="3 6 5 6 21 6"></polyline>
                <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
              </svg>
              Clear Chat
            </button>
          )}
        </div>
      </header>

      {/* Chat Messages Display Container */}
      <div className="chat-container" ref={scrollRef}>
        {messages.length === 0 ? (
          <div className="welcome-screen">
            <div className="welcome-icon-badge" aria-hidden="true">
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" strokeLinecap="round" strokeLinejoin="round">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h6" />
                <polyline points="14 2 14 8 20 8" />
                <path d="M20 8v4" />
                <line x1="8" y1="12" x2="12.5" y2="12" />
                <line x1="8" y1="16" x2="11" y2="16" />
                <circle cx="17" cy="17" r="3" />
                <line x1="19.2" y1="19.2" x2="21.5" y2="21.5" />
              </svg>
            </div>
            <h3>
              {hasDocs ? (
                <>
                  What do you want to <span className="welcome-highlight">find?</span>
                </>
              ) : (
                'Welcome to NovaQuest AI'
              )}
            </h3>
            <p className="welcome-subtitle">
              {hasDocs
                ? 'Ask questions across your indexed documents in English, Hindi, or Hinglish.'
                : 'Upload PDF, TXT, or Markdown files from the sidebar to start querying your knowledge base.'}
            </p>

            {!hasDocs && (
              <div className="quickstart-grid">
                <button type="button" className="quickstart-card" onClick={onLoadSample}>
                  <div className="quickstart-card-header">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                      <polyline points="14 2 14 8 20 8"></polyline>
                      <line x1="12" y1="18" x2="12" y2="12"></line>
                      <line x1="9" y1="15" x2="15" y2="15"></line>
                    </svg>
                    <span>Load Sample Zero-G Guidelines</span>
                  </div>
                  <p>Instantly feed sample orbital workspace rules and jetpack logs to test document Q&amp;A.</p>
                </button>
              </div>
            )}
          </div>
        ) : (
          messages.map((msg, index) => (
            <div key={msg.id ?? index} className={`message-row ${msg.role}`}>
              <div className="avatar">
                {msg.role === 'user' ? '👨‍💻' : '🤖'}
              </div>
              <div className="message-content">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  components={{
                    table: ({ children }) => (
                      <div className="table-scroll-wrapper">
                        <table>{children}</table>
                      </div>
                    ),
                  }}
                >
                  {msg.content}
                </ReactMarkdown>
              </div>
              {onDeleteMessage && msg.role === 'user' && (
                <button
                  className="delete-msg-btn"
                  title="Delete question and answer"
                  onClick={() => onDeleteMessage(index)}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <polyline points="3 6 5 6 21 6"></polyline>
                    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                  </svg>
                </button>
              )}
            </div>
          ))
        )}

        {/* Loading Spinner typing indicator */}
        {isLoading && (
          <div className="message-row assistant">
            <div className="avatar">🤖</div>
            <div className="message-content">
              <div className="typing-indicator">
                <div className="typing-dot"></div>
                <div className="typing-dot"></div>
                <div className="typing-dot"></div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Interactive Input Deck */}
      <div className="input-area">
        <div className="input-glow-wrapper">
          <form className="input-form" onSubmit={handleSubmit}>
            <textarea
              className="chat-input"
              rows="1"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={hasDocs ? "Ask NovaQuest Core..." : "Upload documents in the control panel to query..."}
              disabled={!hasDocs || isLoading}
            />
            <button 
              type="submit" 
              className="send-btn" 
              disabled={!input.trim() || !hasDocs || isLoading}
            >
              <svg viewBox="0 0 24 24">
                <path fill="currentColor" d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
              </svg>
            </button>
          </form>
        </div>
        <div className="input-notice">
          
        </div>
      </div>
    </main>
  );
}
