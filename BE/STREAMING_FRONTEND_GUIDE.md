# 🌊 **Frontend Integration Guide for Streaming Endpoints**

## **Overview**
The DuoRead API provides streaming endpoints using Server-Sent Events (SSE) for real-time AI responses. This guide covers how to integrate these endpoints into your frontend application while preserving formatting.

## **Available Streaming Endpoints**
- `POST /books/chat/stream` - Stream chat responses
- `POST /books/translate/stream` - Stream translation responses  
- `POST /books/simplify/stream` - Stream text simplification
- `POST /books/explain/stream` - Stream text explanations
- `POST /books/summarize/stream` - Stream text summaries

## **🔧 Backend Formatting Preservation**
The backend now preserves LLM formatting by:
- Streaming chunks directly without modification
- Maintaining original spacing, line breaks, and punctuation
- Preserving markdown formatting (if LLM uses it)
- Keeping paragraph structures intact

## **📱 Frontend Integration**

### **1. Basic Streaming Implementation**

```javascript
async function streamAIResponse(endpoint, data, token) {
    const response = await fetch(`http://localhost:8000${endpoint}`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify(data)
    });

    if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let fullText = '';

    try {
        while (true) {
            const { done, value } = await reader.read();
            
            if (done) break;
            
            const chunk = decoder.decode(value, { stream: true });
            const lines = chunk.split('\n');
            
            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    const content = line.slice(6); // Remove 'data: ' prefix
                    
                    if (content === '[DONE]') {
                        console.log('Stream completed');
                        return fullText;
                    } else if (content.startsWith('Error:')) {
                        throw new Error(content);
                    } else if (content) {
                        fullText += content;
                        // Update UI progressively
                        updateUI(fullText);
                    }
                }
            }
        }
    } finally {
        reader.releaseLock();
    }
    
    return fullText;
}
```

### **2. React Hook Implementation**

```javascript
import { useState, useCallback } from 'react';

function useStreamingAI() {
    const [isStreaming, setIsStreaming] = useState(false);
    const [streamedText, setStreamedText] = useState('');
    const [error, setError] = useState(null);

    const streamResponse = useCallback(async (endpoint, data, token) => {
        setIsStreaming(true);
        setStreamedText('');
        setError(null);

        try {
            const response = await fetch(`http://localhost:8000${endpoint}`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify(data)
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let fullText = '';

            while (true) {
                const { done, value } = await reader.read();
                
                if (done) break;
                
                const chunk = decoder.decode(value, { stream: true });
                const lines = chunk.split('\n');
                
                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        const content = line.slice(6);
                        
                        if (content === '[DONE]') {
                            setIsStreaming(false);
                            return fullText;
                        } else if (content.startsWith('Error:')) {
                            throw new Error(content);
                        } else if (content) {
                            fullText += content;
                            setStreamedText(fullText);
                        }
                    }
                }
            }
        } catch (err) {
            setError(err.message);
            setIsStreaming(false);
            throw err;
        }
    }, []);

    return { streamResponse, isStreaming, streamedText, error };
}
```

### **3. Vue.js Composable**

```javascript
import { ref, computed } from 'vue';

export function useStreamingAI() {
    const isStreaming = ref(false);
    const streamedText = ref('');
    const error = ref(null);

    const streamResponse = async (endpoint, data, token) => {
        isStreaming.value = true;
        streamedText.value = '';
        error.value = null;

        try {
            const response = await fetch(`http://localhost:8000${endpoint}`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`
                },
                body: JSON.stringify(data)
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let fullText = '';

            while (true) {
                const { done, value } = await reader.read();
                
                if (done) break;
                
                const chunk = decoder.decode(value, { stream: true });
                const lines = chunk.split('\n');
                
                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        const content = line.slice(6);
                        
                        if (content === '[DONE]') {
                            isStreaming.value = false;
                            return fullText;
                        } else if (content.startsWith('Error:')) {
                            throw new Error(content);
                        } else if (content) {
                            fullText += content;
                            streamedText.value = fullText;
                        }
                    }
                }
            }
        } catch (err) {
            error.value = err.message;
            isStreaming.value = false;
            throw err;
        }
    };

    return { streamResponse, isStreaming, streamedText, error };
}
```

### **4. Angular Service**

```typescript
import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class StreamingAIService {
  private isStreamingSubject = new BehaviorSubject<boolean>(false);
  private streamedTextSubject = new BehaviorSubject<string>('');
  private errorSubject = new BehaviorSubject<string | null>(null);

  isStreaming$ = this.isStreamingSubject.asObservable();
  streamedText$ = this.streamedTextSubject.asObservable();
  error$ = this.errorSubject.asObservable();

  async streamResponse(endpoint: string, data: any, token: string): Promise<string> {
    this.isStreamingSubject.next(true);
    this.streamedTextSubject.next('');
    this.errorSubject.next(null);

    try {
      const response = await fetch(`http://localhost:8000${endpoint}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify(data)
      });

      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const reader = response.body?.getReader();
      if (!reader) throw new Error('No reader available');

      const decoder = new TextDecoder();
      let fullText = '';

      while (true) {
        const { done, value } = await reader.read();
        
        if (done) break;
        
        const chunk = decoder.decode(value, { stream: true });
        const lines = chunk.split('\n');
        
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const content = line.slice(6);
            
            if (content === '[DONE]') {
              this.isStreamingSubject.next(false);
              return fullText;
            } else if (content.startsWith('Error:')) {
              throw new Error(content);
            } else if (content) {
              fullText += content;
              this.streamedTextSubject.next(fullText);
            }
          }
        }
      }
    } catch (err) {
      this.errorSubject.next(err instanceof Error ? err.message : 'Unknown error');
      this.isStreamingSubject.next(false);
      throw err;
    }
  }
}
```

## **🎨 UI Implementation Examples**

### **React Component**

```jsx
import React from 'react';
import { useStreamingAI } from './hooks/useStreamingAI';

function AIResponseComponent() {
    const { streamResponse, isStreaming, streamedText, error } = useStreamingAI();
    const [inputText, setInputText] = useState('');

    const handleTranslate = async () => {
        try {
            await streamResponse('/books/translate/stream', {
                text: inputText,
                current_language: 'English',
                to_language: 'Spanish'
            }, userToken);
        } catch (err) {
            console.error('Translation failed:', err);
        }
    };

    return (
        <div>
            <textarea 
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                placeholder="Enter text to translate..."
            />
            <button onClick={handleTranslate} disabled={isStreaming}>
                {isStreaming ? 'Translating...' : 'Translate'}
            </button>
            
            {isStreaming && (
                <div className="streaming-indicator">
                    <div className="typing-cursor">|</div>
                </div>
            )}
            
            <div className="response-container">
                <pre style={{ whiteSpace: 'pre-wrap' }}>
                    {streamedText}
                </pre>
            </div>
            
            {error && <div className="error">{error}</div>}
        </div>
    );
}
```

### **CSS for Formatting Preservation**

```css
.response-container {
    border: 1px solid #ddd;
    padding: 16px;
    border-radius: 8px;
    background-color: #f9f9f9;
    min-height: 100px;
}

.response-container pre {
    margin: 0;
    font-family: inherit;
    white-space: pre-wrap; /* Preserve formatting */
    word-wrap: break-word;
}

.streaming-indicator {
    display: inline-block;
    margin-left: 8px;
}

.typing-cursor {
    animation: blink 1s infinite;
    font-weight: bold;
    color: #007bff;
}

@keyframes blink {
    0%, 50% { opacity: 1; }
    51%, 100% { opacity: 0; }
}
```

## **📋 Request Examples**

### **Translation**
```javascript
const data = {
    text: "Hello, how are you?",
    current_language: "English",
    to_language: "Spanish"
};
```

### **Simplification**
```javascript
const data = {
    text: "The utilization of sophisticated algorithms enables the optimization of computational processes."
};
```

### **Explanation**
```javascript
const data = {
    text: "Machine learning is a subset of artificial intelligence."
};
```

### **Summarization**
```javascript
const data = {
    text: "Machine learning is a subset of artificial intelligence that focuses on algorithms and statistical models..."
};
```

### **Chat**
```javascript
const data = {
    message: "What is the main theme of this book?",
    context: "Optional context about the book",
    book_id: "optional-book-uuid"
};
```

## **⚠️ Important Notes**

1. **Formatting Preservation**: The backend now preserves all LLM formatting including:
   - Line breaks and paragraphs
   - Spacing and indentation
   - Markdown formatting (if used by LLM)
   - Punctuation and special characters

2. **Error Handling**: Always check for `Error:` prefix in streamed content

3. **Authentication**: Include JWT token in Authorization header

4. **Connection Management**: Properly close readers and handle connection errors

5. **UI Updates**: Update UI progressively as chunks arrive for better UX

6. **Loading States**: Show loading indicators during streaming

7. **Request Cancellation**: Implement abort controllers for long-running requests

## **🚀 Benefits**

- **Real-time feedback**: Users see responses as they're generated
- **Better perceived performance**: No waiting for complete responses  
- **Preserved formatting**: Maintains LLM's original text structure
- **Mobile-friendly**: Works well on slower connections
- **Enhanced UX**: Progressive content loading with visual feedback

This implementation ensures your streaming endpoints work seamlessly with proper formatting preservation! 🎯
