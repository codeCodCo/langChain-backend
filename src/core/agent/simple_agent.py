from typing import Optional, Any, Union

from langchain.agents import create_agent, AgentState
from langchain.agents.middleware import AgentMiddleware, SummarizationMiddleware, TodoListMiddleware, \
    ModelRetryMiddleware, dynamic_prompt, ModelRequest, before_model
from langchain_core.language_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from src.core.agent.context import ContextManager
from src.core.config import LLMProvider, logger
from src.core.db.checkpointer import get_checkpointer
from src.core.llm.llm_factory import create_default_llm_service, create_llm_service
from src.core.prompt.templates import DEFAULT_SYSTEM_PROMPT


class AgentConfig(BaseModel):
    """智能体配置"""
    name: str = Field(default="agent", description="agent名字")
    system_prompt: Optional[str] = None
    llm_provider: Optional[LLMProvider] = None
    # response_format: Optional[dict] = None
    response_format: Optional[Any] = None

class SimpleAgent:
    """
    简单智能体
    """
    def __init__(
            self,
            llm: BaseChatModel,
            tools: Optional[list] = None,
            config: Optional[AgentConfig] = None,
    ) -> None:
        """"""
        self._llm = llm
        self._context = ContextManager()
        self._agent = None
        self._checkpointer = None
        self._tools = tools
        self._config = config or AgentConfig()

    async def init(self) -> CompiledStateGraph:
        """初始化智能体"""

        # 初始化上下文管理器
        # self._context.prepare()

        # 获取checkpointer
        self._checkpointer = await get_checkpointer()

        # 设置系统提示词
        system_prompt = self._config.system_prompt or DEFAULT_SYSTEM_PROMPT
        response_format = self._config.response_format or None

        # 创建 agent
        self._agent = create_agent(
            model=self._llm,
            system_prompt=system_prompt,
            checkpointer=self._checkpointer,
            middleware=get_middleware_list(),
            name=self._config.name,
            tools=self._tools,
            context_schema=AgentConfig,
            response_format=response_format,
        )
        return self._agent

async def get_simple_agent(llm_provider : Optional[str] = None, enable_thinking : Optional[bool] = False, config : Optional[AgentConfig] = None) -> SimpleAgent:
    if llm_provider:
        llm = create_llm_service(llm_provider, thinking = enable_thinking)
        logger.info(" 创建 create_llm_service ")
    else:
        llm = create_default_llm_service()
        logger.info(" 创建 create_default_llm_service ")

    return SimpleAgent(llm, config=config)

def get_middleware_list() -> list[AgentMiddleware]:
    """
    预置中间件方法
    """
    middleware_list: list[AgentMiddleware] = []

    @before_model
    def log_before_model(state: AgentState, runtime: Runtime) -> dict[str, Any] | None:

        print(f"About to call model with {len(state['messages'])} messages")
        return None

    # 自动压缩上下文
    middleware_list.append(
        SummarizationMiddleware(
            model=create_default_llm_service(),
            trigger=[("tokens", 50000), ("messages", 100)],
            keep=("messages", 20),
        )
    )
    logger.info("创建总结上下文模型")

    # TodoList列表
    middleware_list.append(
        TodoListMiddleware()
    )

    # 重试规则
    def should_retry(error: Exception) -> bool:
        # TimeoutError的时候重试
        if isinstance(error, TimeoutError):
            return True
        # 429, 503重试
        if hasattr(error, "status_code"):
            return error.status_code in (429, 503)
        # 不重试
        return False

    # 模型重试
    middleware_list.append(
        ModelRetryMiddleware(
            max_retries=3,
            retry_on=should_retry,
            on_failure="error",
            backoff_factor=2.0,
            initial_delay=0.0,
        )
    )

    # 动态大模型
    # @wrap_model_call
    # def dynamic_model_selection(request: ModelRequest, handler) -> ModelResponse:
    #     llm_provider = request.runtime.context.llm_provider
    #     if llm_provider is None:
    #         # 使用 Agent 初始配置的模型
    #         logging.info("使用初始配置的模型")
    #         return handler(request)
    #
    #     # 获取模型名称
    #     # model_name = request.runtime.context.model_name
    #     # 根据不同的模型名称获取模型
    #     model = create_llm_service(llm_provider).get_llm()
    #     print(" 创建 dynamic_model_selection llm ")
    #
    #     return handler(request.override(model=model))
    # middleware_list.append(dynamic_model_selection)

    # 动态提示词
    @dynamic_prompt
    def professional_prompt(request: ModelRequest) -> str:
        system_prompt = request.system_prompt
        # professional_type: str = request.runtime.context.professional_type
        # if professional_type == ProfessionalTypes.professional:
        #     system_prompt = f"{system_prompt} \n 提供极其详细的说明，要十分的详细，专业。"
        # elif professional_type == ProfessionalTypes.simple:
        #     system_prompt = f"{system_prompt} \n 提供最简单的说明，要最简单，最简明。"
        # else:
        #     system_prompt = f"{system_prompt}"
        return system_prompt
    middleware_list.append(professional_prompt)

    return middleware_list


