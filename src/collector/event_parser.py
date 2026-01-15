# -*- coding: utf-8 -*-
"""事件解析模块

解析Windows事件日志的XML格式数据，提取和验证字段。
从PyLogMaster复用。
"""

import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional, Dict, Any

from src.models.log_event import LogEvent


class EventParser:
    """Windows事件XML解析器

    解析Windows事件日志的XML格式数据，提取所有必需字段。
    """

    # XML命名空间
    NAMESPACES = {
        'event': 'http://schemas.microsoft.com/win/2004/08/events/event'
    }

    def __init__(self):
        """初始化事件解析器"""
        pass

    def parse_event_xml(self, xml_data: str) -> LogEvent:
        """解析XML格式的事件数据

        Args:
            xml_data: XML格式的事件数据字符串

        Returns:
            LogEvent: 解析后的日志事件对象

        Raises:
            ValueError: 如果XML格式无效或缺少必需字段
            ET.ParseError: 如果XML解析失败
        """
        if not xml_data or not xml_data.strip():
            raise ValueError("XML数据不能为空")

        try:
            # 解析XML
            root = ET.fromstring(xml_data)

            # 提取所有字段
            fields = self._extract_fields(root)

            # 验证必需字段
            self._validate_fields(fields)

            # 创建LogEvent对象
            return LogEvent(
                timestamp=fields['timestamp'],
                event_id=fields['event_id'],
                level=fields['level'],
                source=fields['source'],
                task_category=fields['task_category'],
                description=fields['description'],
                raw_xml=xml_data,
                computer=fields.get('computer'),
                user=fields.get('user'),
                channel=fields.get('channel', '')
            )

        except ET.ParseError as e:
            raise ET.ParseError(f"XML解析失败: {e}")
        except Exception as e:
            raise ValueError(f"解析事件数据失败: {e}")

    def _extract_fields(self, root: ET.Element) -> Dict[str, Any]:
        """从XML根元素提取所有字段

        Args:
            root: XML根元素

        Returns:
            Dict: 包含所有提取字段的字典
        """
        fields = {}

        # 提取System部分
        system = root.find('event:System', self.NAMESPACES)
        if system is None:
            system = root.find('System')  # 尝试不带命名空间

        if system is not None:
            # 提取事件ID
            event_id_elem = system.find('event:EventID', self.NAMESPACES)
            if event_id_elem is None:
                event_id_elem = system.find('EventID')
            fields['event_id'] = int(event_id_elem.text) if event_id_elem is not None else 0

            # 提取级别
            level_elem = system.find('event:Level', self.NAMESPACES)
            if level_elem is None:
                level_elem = system.find('Level')
            level_value = int(level_elem.text) if level_elem is not None else 4
            fields['level'] = self._level_to_string(level_value)

            # 提取时间戳
            time_created = system.find('event:TimeCreated', self.NAMESPACES)
            if time_created is None:
                time_created = system.find('TimeCreated')

            if time_created is not None:
                system_time = time_created.get('SystemTime')
                if system_time:
                    # 解析ISO 8601格式时间
                    try:
                        # 处理带微秒和时区的格式
                        if '.' in system_time:
                            # 移除时区标记并解析
                            system_time = system_time.replace('Z', '+00:00')
                            fields['timestamp'] = datetime.fromisoformat(system_time.replace('Z', '+00:00'))
                        else:
                            fields['timestamp'] = datetime.fromisoformat(system_time.replace('Z', ''))
                    except Exception:
                        fields['timestamp'] = datetime.now()
                else:
                    fields['timestamp'] = datetime.now()
            else:
                fields['timestamp'] = datetime.now()

            # 提取事件源
            provider = system.find('event:Provider', self.NAMESPACES)
            if provider is None:
                provider = system.find('Provider')
            fields['source'] = provider.get('Name', 'Unknown') if provider is not None else 'Unknown'

            # 提取任务类别
            task = system.find('event:Task', self.NAMESPACES)
            if task is None:
                task = system.find('Task')
            fields['task_category'] = task.text if task is not None and task.text else 'None'

            # 提取计算机名
            computer = system.find('event:Computer', self.NAMESPACES)
            if computer is None:
                computer = system.find('Computer')
            fields['computer'] = computer.text if computer is not None else None

            # 提取用户SID
            security = system.find('event:Security', self.NAMESPACES)
            if security is None:
                security = system.find('Security')
            if security is not None:
                user_id = security.get('UserID')
                fields['user'] = user_id if user_id else None
            else:
                fields['user'] = None

            # 提取通道名
            channel = system.find('event:Channel', self.NAMESPACES)
            if channel is None:
                channel = system.find('Channel')
            fields['channel'] = channel.text if channel is not None and channel.text else ''

        # 提取EventData部分（描述信息）
        event_data = root.find('event:EventData', self.NAMESPACES)
        if event_data is None:
            event_data = root.find('EventData')

        description_parts = []
        if event_data is not None:
            # 提取所有Data元素
            for data in event_data.findall('event:Data', self.NAMESPACES):
                if data.text:
                    description_parts.append(data.text)

            # 如果没有找到带命名空间的，尝试不带命名空间
            if not description_parts:
                for data in event_data.findall('Data'):
                    if data.text:
                        description_parts.append(data.text)

        # 如果没有EventData，尝试提取RenderingInfo
        if not description_parts:
            rendering_info = root.find('event:RenderingInfo', self.NAMESPACES)
            if rendering_info is None:
                rendering_info = root.find('RenderingInfo')

            if rendering_info is not None:
                message = rendering_info.find('event:Message', self.NAMESPACES)
                if message is None:
                    message = rendering_info.find('Message')
                if message is not None and message.text:
                    description_parts.append(message.text)

        fields['description'] = ' | '.join(description_parts) if description_parts else '无描述'

        return fields

    def _level_to_string(self, level: int) -> str:
        """将数字级别转换为字符串

        Args:
            level: 数字级别 (0-5)

        Returns:
            str: 级别字符串
        """
        level_map = {
            0: 'Information',  # LogAlways
            1: 'Critical',
            2: 'Error',
            3: 'Warning',
            4: 'Information',
            5: 'Verbose'
        }
        return level_map.get(level, 'Information')

    def _validate_fields(self, fields: Dict[str, Any]) -> None:
        """验证提取的字段是否完整

        Args:
            fields: 提取的字段字典

        Raises:
            ValueError: 如果缺少必需字段
        """
        required_fields = ['timestamp', 'event_id', 'level', 'source', 'task_category', 'description']

        for field in required_fields:
            if field not in fields:
                raise ValueError(f"缺少必需字段: {field}")

            # 检查字段值是否有效
            if field == 'event_id' and not isinstance(fields[field], int):
                raise ValueError(f"字段 '{field}' 必须是整数")

            if field in ['level', 'source', 'task_category', 'description']:
                if not fields[field] or (isinstance(fields[field], str) and not fields[field].strip()):
                    raise ValueError(f"字段 '{field}' 不能为空")

    def extract_field(self, xml_data: str, field_name: str) -> Optional[Any]:
        """从XML数据中提取单个字段

        Args:
            xml_data: XML格式的事件数据
            field_name: 要提取的字段名

        Returns:
            提取的字段值，如果不存在返回None
        """
        try:
            root = ET.fromstring(xml_data)
            fields = self._extract_fields(root)
            return fields.get(field_name)
        except Exception:
            return None

    def validate_xml(self, xml_data: str) -> bool:
        """验证XML数据格式是否有效

        Args:
            xml_data: XML格式的事件数据

        Returns:
            bool: 有效返回True，无效返回False
        """
        try:
            root = ET.fromstring(xml_data)
            fields = self._extract_fields(root)
            self._validate_fields(fields)
            return True
        except Exception:
            return False
