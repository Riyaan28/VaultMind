# Aurora Meridian Platform Architecture

The fictional platform uses a React web client, a FastAPI service layer, PostgreSQL for authoritative records, Qdrant for document vectors, and a local Ollama model for grounded generation. Services communicate over private networks and all document retrieval passes through the policy engine.
