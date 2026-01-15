# -*- coding: utf-8 -*-
"""预定义的日志级别告警规则

定义Windows事件日志的默认告警规则，包括：
- 应用程序日志级别规则
- 系统日志级别规则
- Setup日志级别规则
- 安全日志关键字规则

作者: PyLogMaster Agent
创建时间: 2026-01-13
"""

from typing import List

from ..models.rule import Rule, Condition, Action, Operator
from ..models.agent_models import Severity


# 默认动作：桌面告警
_DESKTOP_ALERT_ACTION = Action(type="alert", params={"channel": "desktop"})


def _create_level_rule(
    name: str,
    description: str,
    channel: str,
    level_values: List[str],
    severity: Severity,
    category: str
) -> Rule:
    """创建基于日志级别的规则

    Args:
        name: 规则名称
        description: 规则描述
        channel: 日志渠道（如 application, system, security）
        level_values: 级别值列表
        severity: 触发后的严重级别
        category: 规则分类

    Returns:
        规则对象
    """
    channels = [channel, channel.capitalize(), _translate_channel(channel)]
    conditions = [
        Condition(field="channel", operator=Operator.IN, value=channels),
        Condition(field="level", operator=Operator.IN, value=level_values),
    ]

    return Rule(
        name=name,
        description=description,
        conditions=conditions,
        severity=severity,
        actions=[_DESKTOP_ALERT_ACTION],
        enabled=True,
        category=category,
        is_system=True
    )


def _create_keyword_rule(
    name: str,
    description: str,
    channel: str,
    keyword: str,
    severity: Severity,
    category: str
) -> Rule:
    """创建基于关键字的规则

    Args:
        name: 规则名称
        description: 规则描述
        channel: 日志渠道
        keyword: 关键字
        severity: 触发后的严重级别
        category: 规则分类

    Returns:
        规则对象
    """
    channels = [channel, channel.capitalize(), _translate_channel(channel)]
    conditions = [
        Condition(field="channel", operator=Operator.IN, value=channels),
        Condition(field="description", operator=Operator.CONTAINS, value=keyword),
    ]

    return Rule(
        name=name,
        description=description,
        conditions=conditions,
        severity=severity,
        actions=[_DESKTOP_ALERT_ACTION],
        enabled=True,
        category=category,
        is_system=True
    )


def _create_event_id_rule(
    name: str,
    description: str,
    channel: str,
    event_id: int,
    severity: Severity,
    category: str
) -> Rule:
    """创建基于事件ID的规则

    Args:
        name: 规则名称
        description: 规则描述
        channel: 日志渠道
        event_id: 事件ID
        severity: 触发后的严重级别
        category: 规则分类

    Returns:
        规则对象
    """
    channels = [channel, channel.capitalize(), _translate_channel(channel)]
    conditions = [
        Condition(field="channel", operator=Operator.IN, value=channels),
        Condition(field="event_id", operator=Operator.EQUAL, value=event_id),
    ]

    return Rule(
        name=name,
        description=description,
        conditions=conditions,
        severity=severity,
        actions=[_DESKTOP_ALERT_ACTION],
        enabled=True,
        category=category,
        is_system=True
    )


def _translate_channel(channel: str) -> str:
    """翻译渠道名称为中文

    Args:
        channel: 英文渠道名

    Returns:
        中文渠道名
    """
    translations = {
        "application": "应用程序",
        "system": "系统",
        "security": "安全",
        "setup": "安装",
    }
    return translations.get(channel.lower(), channel)


def _get_application_rules() -> List[Rule]:
    """获取应用程序日志规则"""
    rules = []

    # Error 级别
    rules.append(_create_level_rule(
        name="application_error_high",
        description="应用程序错误级别日志",
        channel="application",
        level_values=["Error", "error", "错误"],
        severity=Severity.HIGH,
        category="应用程序"
    ))

    # Warning 级别
    rules.append(_create_level_rule(
        name="application_warning",
        description="应用程序警告级别日志",
        channel="application",
        level_values=["Warning", "warning", "警告"],
        severity=Severity.WARNING,
        category="应用程序"
    ))

    # Critical 级别
    rules.append(_create_level_rule(
        name="application_critical",
        description="应用程序严重级别日志",
        channel="application",
        level_values=["Critical", "critical", "严重"],
        severity=Severity.CRITICAL,
        category="应用程序"
    ))

    return rules


def _get_system_rules() -> List[Rule]:
    """获取系统日志规则"""
    rules = []

    # Error 级别
    rules.append(_create_level_rule(
        name="system_error_high",
        description="系统错误级别日志",
        channel="system",
        level_values=["Error", "error", "错误"],
        severity=Severity.HIGH,
        category="系统"
    ))

    # Warning 级别
    rules.append(_create_level_rule(
        name="system_warning",
        description="系统警告级别日志",
        channel="system",
        level_values=["Warning", "warning", "警告"],
        severity=Severity.WARNING,
        category="系统"
    ))

    # Critical 级别
    rules.append(_create_level_rule(
        name="system_critical",
        description="系统严重级别日志",
        channel="system",
        level_values=["Critical", "critical", "严重"],
        severity=Severity.CRITICAL,
        category="系统"
    ))

    return rules


def _get_setup_rules() -> List[Rule]:
    """获取Setup日志规则"""
    rules = []

    # Error 级别
    rules.append(_create_level_rule(
        name="setup_error_high",
        description="Setup错误级别日志",
        channel="setup",
        level_values=["Error", "error", "错误"],
        severity=Severity.HIGH,
        category="Setup"
    ))

    # Warning 级别
    rules.append(_create_level_rule(
        name="setup_warning",
        description="Setup警告级别日志",
        channel="setup",
        level_values=["Warning", "warning", "警告"],
        severity=Severity.WARNING,
        category="Setup"
    ))

    return rules


def _get_security_rules() -> List[Rule]:
    """获取安全日志规则"""
    rules = []

    # 审核失败（中文）
    rules.append(_create_keyword_rule(
        name="security_audit_failure_high",
        description="安全审核失败事件",
        channel="security",
        keyword="审核失败",
        severity=Severity.HIGH,
        category="安全"
    ))

    # 审核失败（英文）
    rules.append(_create_keyword_rule(
        name="security_audit_failure_en",
        description="安全审核失败事件(英文)",
        channel="security",
        keyword="failure",
        severity=Severity.HIGH,
        category="安全"
    ))

    # 特权分配
    rules.append(_create_keyword_rule(
        name="security_privilege_critical",
        description="安全特权分配事件",
        channel="security",
        keyword="特权",
        severity=Severity.CRITICAL,
        category="安全"
    ))

    # 管理员活动
    rules.append(_create_keyword_rule(
        name="security_admin_access",
        description="管理员帐户活动",
        channel="security",
        keyword="管理员",
        severity=Severity.WARNING,
        category="安全"
    ))

    # 帐户活动
    rules.append(_create_keyword_rule(
        name="security_account_activity",
        description="帐户安全活动",
        channel="security",
        keyword="帐户",
        severity=Severity.WARNING,
        category="安全"
    ))

    # 日志清除
    rules.append(_create_keyword_rule(
        name="security_log_cleared_critical",
        description="安全日志清除事件",
        channel="security",
        keyword="清除",
        severity=Severity.CRITICAL,
        category="安全"
    ))

    # 登录失败事件ID 4625
    rules.append(_create_event_id_rule(
        name="security_login_failed_4625",
        description="登录失败事件(4625)",
        channel="security",
        event_id=4625,
        severity=Severity.HIGH,
        category="安全"
    ))

    # 登录失败事件ID 4628
    rules.append(_create_event_id_rule(
        name="security_login_failed_4628",
        description="登录失败事件(4628)",
        channel="security",
        event_id=4628,
        severity=Severity.HIGH,
        category="安全"
    ))

    # 特殊登录事件 4672
    rules.append(_create_event_id_rule(
        name="security_special_logon_4672",
        description="特殊登录分配特权事件(4672)",
        channel="security",
        event_id=4672,
        severity=Severity.WARNING,
        category="安全"
    ))

    return rules


def get_default_log_level_rules() -> List[Rule]:
    """获取预定义的日志级别告警规则

    根据不同日志源和级别/关键字定义告警触发规则。
    这些规则被标记为系统规则(is_system=True)，可以一键恢复出厂设置。

    Returns:
        预定义规则列表
    """
    rules = []

    # 添加各类规则
    rules.extend(_get_application_rules())
    rules.extend(_get_system_rules())
    rules.extend(_get_setup_rules())
    rules.extend(_get_security_rules())

    return rules


def get_default_rules_dict() -> List[dict]:
    """获取预定义规则的字典格式

    Returns:
        规则字典列表
    """
    return [rule.to_dict() for rule in get_default_log_level_rules()]
