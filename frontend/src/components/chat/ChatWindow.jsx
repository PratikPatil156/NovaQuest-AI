import { useState, useEffect, useRef, memo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

const REMARK_PLUGINS = [remarkGfm];

const MARKDOWN_COMPONENTS = {
  table: ({ children }) => (
    <div className="table-scroll-wrapper">
      <table>{children}</table>
    </div>
  ),
};

const MessageBubble = memo(function MessageBubble({ msg, index, onDeleteMessage }) {
  return (
    <div className={`message-row ${msg.role} ${msg.isStreaming ? 'is-streaming' : ''}`}>
      <div className="avatar">
        {msg.role === 'user' ? '👨‍💻' : '🤖'}
      </div>
      <div className="message-content">
        <ReactMarkdown
          remarkPlugins={REMARK_PLUGINS}
          components={MARKDOWN_COMPONENTS}
        >
          {msg.content}
        </ReactMarkdown>
        {msg.isStreaming && <span className="streaming-cursor" aria-hidden="true" />}
      </div>
      {onDeleteMessage && msg.role === 'user' && (
        <button
          className="delete-msg-btn"
          title="Delete question and answer"
          aria-label="Delete question and answer"
          onClick={() => onDeleteMessage(index)}
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points="3 6 5 6 21 6" />
            <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
          </svg>
        </button>
      )}
    </div>
  );
});

export default function ChatWindow({
  messages,
  onSend,
  isLoading,
  hasDocs,
  docCount = 0,
  onDeleteMessage,
  onClearMessages,
  onOpenSidebar,
}) {
  const [input, setInput] = useState('');
  const scrollRef = useRef(null);
  const prevMessageCountRef = useRef(0);
  const lastMsg = messages[messages.length - 1];
  const isStreaming = Boolean(lastMsg?.isStreaming);
  const isBusy = isLoading || isStreaming;

  // Auto-scroll on new messages, loading start, or streamed token updates near bottom
  useEffect(() => {
    const addedMessages = messages.length > prevMessageCountRef.current;
    prevMessageCountRef.current = messages.length;
    const el = scrollRef.current;
    if (!el) return;

    const isNearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 140;
    if (addedMessages || isLoading || (isStreaming && isNearBottom)) {
      requestAnimationFrame(() => {
        if (scrollRef.current) {
          scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
      });
    }
  }, [messages, isLoading, isStreaming]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!input.trim() || isBusy) return;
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
      <header className="workspace-header">
        <div className="header-left">
          {onOpenSidebar && (
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={onOpenSidebar}
              aria-label="Open documents sidebar"
              title="Documents & Settings"
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="3" y1="6" x2="21" y2="6" />
                <line x1="3" y1="12" x2="21" y2="12" />
                <line x1="3" y1="18" x2="21" y2="18" />
              </svg>
              {docCount > 0 && <span className="mobile-menu-badge">{docCount}</span>}
            </button>
          )}
          <div className="header-icon-badge" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <polyline points="14 2 14 8 20 8" />
              <line x1="8" y1="13" x2="16" y2="13" />
              <line x1="8" y1="17" x2="13" y2="17" />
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
                <polyline points="3 6 5 6 21 6" />
                <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
              </svg>
              <span className="clear-chat-label">Clear Chat</span>
            </button>
          )}
        </div>
      </header>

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
            {!hasDocs && onOpenSidebar && (
              <button
                type="button"
                className="welcome-upload-cta"
                onClick={onOpenSidebar}
              >
                + Open Sidebar & Upload Files
              </button>
            )}
          </div>
        ) : (
          messages.map((msg, index) => (
            <MessageBubble
              key={msg.id ?? index}
              msg={msg}
              index={index}
              onDeleteMessage={onDeleteMessage}
            />
          ))
        )}

        {isLoading && (
          <div className="message-row assistant">
            <div className="avatar">🤖</div>
            <div className="message-content">
              <div className="typing-indicator">
                <div className="typing-dot" />
                <div className="typing-dot" />
                <div className="typing-dot" />
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="input-area">
        <div className="input-glow-wrapper">
          <form className="input-form" onSubmit={handleSubmit}>
            <textarea
              className="chat-input"
              rows="1"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={hasDocs ? 'Ask NovaQuest Core...' : 'Upload documents in the control panel to query...'}
              disabled={!hasDocs || isBusy}
            />
            <button
              type="submit"
              className="send-btn"
              disabled={!input.trim() || !hasDocs || isBusy}
            >
              <svg viewBox="0 0 24 24">
                <path fill="currentColor" d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
              </svg>
            </button>
          </form>
        </div>
        <div className="input-notice" />
      </div>
    </main>
  );
}
