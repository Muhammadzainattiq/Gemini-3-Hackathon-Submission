# SSE Streaming with LangGraph - Quick Reference

## Basic Pattern

```python
@router.post("/stream")
async def stream_endpoint(
    request: dict,
    current_user: dict = Depends(jwt_authenticate)
):
    async def generate():
        try:
            from utils.agent import agent_graph
            
            config = {"configurable": {"thread_id": current_user["user_id"]}}
            state = {"messages": [{"role": "user", "content": request["message"]}]}
            
            streamed = False
            async for event in agent_graph.astream_events(state, config, version="v2"):
                if event["event"] == "on_chat_model_stream":
                    chunk_obj = event["data"].get("chunk")
                    content = chunk_obj.content if hasattr(chunk_obj, 'content') else chunk_obj
                    yield f"data: {content}\n\n"
                    streamed = True
            
            if not streamed:  # Fallback
                async for step in agent_graph.astream(state, config):
                    msg = step.get("messages", [{}])[-1]
                    yield f"data: {msg.content}\n\n"
            
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: Error: {str(e)}\n\n"
    
    return StreamingResponse(
        generate(),
        media_type="text/plain",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"}
    )
```

## Key Points

1. **Event Extraction**
   - Use `astream_events()` with `version="v2"`
   - Filter for `event["event"] == "on_chat_model_stream"`
   - Extract content: `event["data"]["chunk"].content`

2. **SSE Format**
   ```
   yield f"data: {content}\n\n"  # Double newline required
   yield "data: [DONE]\n\n"      # Signal completion
   ```

3. **Fallback Logic**
   ```python
   if not streamed:
       async for step in agent_graph.astream(state, config):
           # Stream final message
   ```

4. **Database in Generator**
   ```python
   db_session = next(get_db())
   try:
       # Use session
   finally:
       db_session.close()
   ```

5. **Response Headers**
   ```python
   headers={
       "Cache-Control": "no-cache",
       "Connection": "keep-alive",
       "Content-Type": "text/plain; charset=utf-8"
   }
   ```



## Common Patterns

### Simple LLM (No Agent)
```python
async for chunk in get_llm().astream(prompt):
    yield f"data: {chunk}\n\n"
```

### With Error Message
```python
try:
    # streaming code
except Exception as e:
    yield f"data: Error: {str(e)}\n\n"
```

### Event Filtering
```python
if event["event"] == "on_chat_model_stream":
    # handle streaming
elif event["event"] == "on_tool_start":
    # handle tool calls
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| No content streaming | Check `astream_events()` returns events, verify event type is correct |
| Connection closes early | Add `Connection: keep-alive` header, ensure continuous data flow |
| Client doesn't parse | Verify `\n\n` after each `data:` line, send `[DONE]` signal |
| Garbled text | Check UTF-8 encoding, avoid double-encoding |
| Memory leak | Close DB sessions, use generators (yield) not lists |

