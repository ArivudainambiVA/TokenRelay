from locust import HttpUser, between, task


class ChatUser(HttpUser):
    wait_time = between(0.01, 0.05)

    @task
    def chat_completion(self) -> None:
        self.client.post(
            "/v1/chat/completions",
            json={
                "model": "mock-model",
                "messages": [{"role": "user", "content": "Say hello"}],
            },
            name="/v1/chat/completions",
        )
