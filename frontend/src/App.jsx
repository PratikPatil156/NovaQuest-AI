import { useState, useEffect, useCallback, useRef, lazy, Suspense } from 'react';
import { useAuth } from './hooks/useAuth';
import { apiUrl } from './services/apiClient';

const Sidebar = lazy(() => import('./components/sidebar/Sidebar'));
const ChatWindow = lazy(() => import('./components/chat/ChatWindow'));
const AuthPage = lazy(() => import('./components/auth/AuthPage'));
const LandingPage = lazy(() => import('./components/landing/LandingPage'));

function FullScreenLoader() {
  return (
    <div className="auth-loading-screen">
      <div className="typing-indicator">
        <div className="typing-dot" />
        <div className="typing-dot" />
        <div className="typing-dot" />
      </div>
    </div>
  );
}

const EMPTY_STATS = { connected: false, has_api_key: false, chunk_count: 0, documents: [] };

const createMessageId = () =>
  typeof crypto !== 'undefined' && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

const getChatHistoryKey = (userId) => `novaquest_chat_history_${userId || 'guest'}`;

const loadSavedMessages = (userId) => {
  try {
    const saved = localStorage.getItem(getChatHistoryKey(userId));
    const parsed = saved ? JSON.parse(saved) : [];
    if (!Array.isArray(parsed)) return [];
    return parsed.map((msg) => ({ ...msg, isStreaming: false }));
  } catch {
    return [];
  }
};

export default function App() {
  const { token, user, isCheckingAuth, handleAuthSuccess, logout, authFetch } = useAuth();
  const [stats, setStats] = useState(EMPTY_STATS);
  const [messages, setMessages] = useState(() => loadSavedMessages(user?.id));
  const [isUploading, setIsUploading] = useState(false);
  const [uploadLabel, setUploadLabel] = useState('');
  const [isResetting, setIsResetting] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isConnecting, setIsConnecting] = useState(true);
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [authView, setAuthView] = useState(() => {
    const path = window.location.pathname.toLowerCase();
    if (path === '/signin' || path === '/login') return 'signin';
    if (path === '/signup' || path === '/register') return 'signup';
    return null;
  });
  const pendingDeletesRef = useRef(new Set());
  const statsEpochRef = useRef(0);

  const onAuth = useCallback((accessToken, authUser) => {
    setIsConnecting(true);
    pendingDeletesRef.current.clear();
    statsEpochRef.current += 1;
    handleAuthSuccess(accessToken, authUser);
    setMessages(loadSavedMessages(authUser?.id));
    setAuthView(null);
  }, [handleAuthSuccess]);

  const onLogout = useCallback(() => {
    logout();
    pendingDeletesRef.current.clear();
    statsEpochRef.current += 1;
    setMessages([]);
    setStats(EMPTY_STATS);
    setIsConnecting(true);
    setIsSidebarOpen(false);
    setAuthView('signin');
  }, [logout]);

  useEffect(() => {
    if (!isSidebarOpen) return undefined;
    const handleEsc = (e) => {
      if (e.key === 'Escape') setIsSidebarOpen(false);
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [isSidebarOpen]);

  useEffect(() => {
    if (!user?.id) return;
    if (messages.some((msg) => msg.isStreaming)) return;
    try {
      localStorage.setItem(getChatHistoryKey(user.id), JSON.stringify(messages));
    } catch (error) {
      console.error('Failed to save chat history:', error);
    }
  }, [messages, user?.id]);

  const userId = user?.id;

  useEffect(() => {
    if (!token || !userId) return undefined;
    let isMounted = true;

    const loadStats = async () => {
      const requestEpoch = statsEpochRef.current;
      try {
        const response = await authFetch('/api/stats');
        if (!isMounted || requestEpoch !== statsEpochRef.current) return;
        if (response.ok) {
          const data = await response.json();
          if (!isMounted || requestEpoch !== statsEpochRef.current) return;
          const visibleDocs = (data.documents || []).filter(
            (doc) => !pendingDeletesRef.current.has(doc)
          );
          setStats({
            ...data,
            documents: visibleDocs,
            chunk_count: visibleDocs.length === 0 ? 0 : data.chunk_count,
          });
        } else {
          setStats((prev) => ({ ...prev, connected: false }));
        }
      } catch (error) {
        console.error('API Connection Error:', error);
        if (isMounted) setStats((prev) => ({ ...prev, connected: false }));
      } finally {
        if (isMounted) setIsConnecting(false);
      }
    };

    loadStats();
    const interval = setInterval(loadStats, 60000);
    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [token, userId, authFetch]);

  const handleUpload = async (files) => {
    if (files.length === 0) return;
    setIsUploading(true);
    setUploadLabel('Preparing upload...');
    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
      formData.append('files', files[i]);
    }

    try {
      const result = await new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open('POST', apiUrl('/api/upload'));
        if (token) {
          xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        }
        xhr.timeout = 180000;

        xhr.upload.onprogress = (event) => {
          if (!event.lengthComputable) return;
          const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
          setUploadLabel(pct < 100 ? `Uploading ${pct}%...` : 'Indexing document...');
        };

        xhr.upload.onload = () => {
          setUploadLabel('Indexing document...');
        };

        xhr.onload = () => {
          let parsed;
          try {
            parsed = xhr.responseText ? JSON.parse(xhr.responseText) : {};
          } catch {
            parsed = null;
          }
          resolve({ status: xhr.status, data: parsed });
        };

        xhr.onerror = () => reject(new Error('Network error uploading files. Ensure the backend service is running.'));
        xhr.ontimeout = () => reject(new Error('Upload timed out. Try a smaller file or wait a moment for the server.'));
        xhr.send(formData);
      });

      if (result.status === 401) {
        onLogout();
        return;
      }

      if (result.status >= 200 && result.status < 300 && result.data) {
        statsEpochRef.current += 1;
        const visibleDocs = (result.data.documents || []).filter(
          (doc) => !pendingDeletesRef.current.has(doc)
        );
        setStats((prev) => ({
          ...prev,
          connected: true,
          chunk_count: visibleDocs.length === 0 ? 0 : result.data.chunk_count,
          documents: visibleDocs,
        }));
        if (result.data.summary?.failed_count > 0) {
          const failedDetails = (result.data.details || [])
            .filter((d) => d.status === 'failed')
            .map((d) => `${d.filename}: ${d.error}`)
            .join('\n');
          alert(`Some files failed to ingest:\n${failedDetails}`);
        }
      } else {
        const fallbackMsg = result.status >= 502
          ? 'Backend server timed out or is waking up. Please wait a few seconds and retry.'
          : `Server error (${result.status})`;
        alert(`Ingestion failed: ${result.data?.detail || fallbackMsg}`);
      }
    } catch (error) {
      console.error('Error uploading files:', error);
      alert(error.message || 'Network error uploading files. Ensure the backend service is running.');
    } finally {
      setIsUploading(false);
      setUploadLabel('');
    }
  };

  const handleDeleteDoc = async (filename) => {
    if (pendingDeletesRef.current.has(filename)) return;
    pendingDeletesRef.current.add(filename);
    statsEpochRef.current += 1;

    setStats((prev) => {
      const remaining = (prev.documents || []).filter((doc) => doc !== filename);
      return {
        ...prev,
        documents: remaining,
        chunk_count: remaining.length === 0 ? 0 : prev.chunk_count,
      };
    });

    try {
      const response = await authFetch(`/api/documents/${encodeURIComponent(filename)}`, {
        method: 'DELETE',
      });
      pendingDeletesRef.current.delete(filename);
      statsEpochRef.current += 1;

      if (response.ok) {
        const result = await response.json();
        const visibleDocs = (result.documents || []).filter(
          (doc) => !pendingDeletesRef.current.has(doc)
        );
        setStats((prev) => ({
          ...prev,
          connected: true,
          chunk_count: visibleDocs.length === 0 ? 0 : result.chunk_count,
          documents: visibleDocs,
        }));
      } else if (response.status !== 401) {
        setStats((prev) => ({
          ...prev,
          documents: prev.documents?.includes(filename)
            ? prev.documents
            : [...(prev.documents || []), filename].sort(),
        }));
        alert('Could not delete document.');
      }
    } catch (error) {
      pendingDeletesRef.current.delete(filename);
      statsEpochRef.current += 1;
      console.error('Error deleting document:', error);
      setStats((prev) => ({
        ...prev,
        documents: prev.documents?.includes(filename)
          ? prev.documents
          : [...(prev.documents || []), filename].sort(),
      }));
      alert('Network error deleting document.');
    }
  };

  const handleResetDb = async () => {
    setIsResetting(true);
    statsEpochRef.current += 1;
    try {
      const response = await authFetch('/api/reset', { method: 'POST' });
      if (response.ok) {
        pendingDeletesRef.current.clear();
        statsEpochRef.current += 1;
        setStats((prev) => ({ ...prev, connected: true, chunk_count: 0, documents: [] }));
        setMessages([]);
      } else if (response.status !== 401) {
        alert('Error resetting database.');
      }
    } catch (error) {
      console.error('Error resetting DB:', error);
    } finally {
      setIsResetting(false);
    }
  };

  const handleDeleteMessage = useCallback((indexToDelete) => {
    setMessages((prev) => {
      const targetMsg = prev[indexToDelete];
      if (targetMsg?.role === 'user' && prev[indexToDelete + 1]?.role === 'assistant') {
        return prev.filter((_, idx) => idx !== indexToDelete && idx !== indexToDelete + 1);
      }
      return prev.filter((_, idx) => idx !== indexToDelete);
    });
  }, []);

  const handleClearMessages = useCallback(() => {
    setMessages([]);
  }, []);

  const handleSend = async (queryText) => {
    const assistantMsgId = createMessageId();
    setMessages((prev) => [...prev, { id: createMessageId(), role: 'user', content: queryText }]);
    setIsLoading(true);

    let assistantAdded = false;
    const appendAssistantToken = (chunkText) => {
      if (!chunkText) return;
      if (!assistantAdded) {
        assistantAdded = true;
        setIsLoading(false);
        setMessages((prev) => [
          ...prev,
          { id: assistantMsgId, role: 'assistant', content: chunkText, isStreaming: true },
        ]);
        return;
      }
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === assistantMsgId ? { ...msg, content: `${msg.content}${chunkText}` } : msg
        )
      );
    };

    const finalizeAssistant = () => {
      if (!assistantAdded) return;
      setMessages((prev) =>
        prev.map((msg) => (msg.id === assistantMsgId ? { ...msg, isStreaming: false } : msg))
      );
    };

    try {
      const response = await authFetch('/api/query/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: queryText }),
      });

      if (response.ok) {
        const contentType = response.headers.get('content-type') || '';
        if (response.body && contentType.includes('text/event-stream')) {
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';

          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');

            const events = buffer.split('\n\n');
            buffer = events.pop() || '';

            for (const eventBlock of events) {
              for (const line of eventBlock.split('\n')) {
                if (!line.startsWith('data:')) continue;
                const jsonStr = line.slice(5).trim();
                if (!jsonStr) continue;
                try {
                  const payload = JSON.parse(jsonStr);
                  if (payload.token) {
                    appendAssistantToken(payload.token);
                  } else if (payload.error) {
                    appendAssistantToken(`\n\n❌ **Core Connection Fault:** ${payload.error}`);
                  }
                } catch {
                  // Ignore malformed SSE payload fragments
                }
              }
            }
          }

          if (!assistantAdded) {
            setMessages((prev) => [
              ...prev,
              { id: assistantMsgId, role: 'assistant', content: '🔍 **No Results:** Empty response from engine.' },
            ]);
          } else {
            finalizeAssistant();
          }
        } else {
          const result = await response.json();
          setMessages((prev) => [...prev, { id: assistantMsgId, role: 'assistant', content: result.answer }]);
        }
      } else if (response.status !== 401) {
        let errDetail = 'The retrieval synthesis system encountered an internal execution exception.';
        try {
          const errorData = await response.json();
          if (errorData.detail) errDetail = errorData.detail;
        } catch {
          // Ignore non-JSON error responses
        }
        setMessages((prev) => [
          ...prev,
          { id: assistantMsgId, role: 'assistant', content: `❌ **Core Connection Fault:** ${errDetail}` },
        ]);
      }
    } catch (error) {
      console.error('Error querying engine:', error);
      if (assistantAdded) {
        finalizeAssistant();
      } else {
        setMessages((prev) => [
          ...prev,
          {
            id: assistantMsgId,
            role: 'assistant',
            content: '❌ **Network Connection Fault:** Could not reach the backend service.',
          },
        ]);
      }
    } finally {
      setIsLoading(false);
    }
  };

  if (isCheckingAuth && !user) {
    return <FullScreenLoader />;
  }

  if (!token || !user) {
    if (!authView) {
      return (
        <Suspense fallback={<FullScreenLoader />}>
          <LandingPage
            onSignIn={() => setAuthView('signin')}
            onGetStarted={() => setAuthView('signup')}
          />
        </Suspense>
      );
    }
    return (
      <Suspense fallback={<FullScreenLoader />}>
        <AuthPage
          key={authView}
          initialMode={authView}
          onAuthSuccess={onAuth}
          onBackToHome={() => setAuthView(null)}
        />
      </Suspense>
    );
  }

  return (
    <Suspense fallback={<FullScreenLoader />}>
      <div className="app-container">
        <div
          className={`sidebar-backdrop ${isSidebarOpen ? 'is-open' : ''}`}
          onClick={() => setIsSidebarOpen(false)}
          aria-hidden="true"
        />
        <Sidebar
          stats={stats}
          user={user}
          onLogout={onLogout}
          onUpload={handleUpload}
          onDeleteDoc={handleDeleteDoc}
          onResetDb={handleResetDb}
          isUploading={isUploading}
          uploadLabel={uploadLabel}
          isResetting={isResetting}
          isConnecting={isConnecting}
          isOpen={isSidebarOpen}
          onClose={() => setIsSidebarOpen(false)}
        />
        <ChatWindow
          messages={messages}
          onSend={handleSend}
          isLoading={isLoading}
          hasDocs={stats.chunk_count > 0}
          docCount={stats.documents?.length || 0}
          onDeleteMessage={handleDeleteMessage}
          onClearMessages={handleClearMessages}
          onOpenSidebar={() => setIsSidebarOpen(true)}
        />
      </div>
    </Suspense>
  );
}
