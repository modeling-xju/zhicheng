package edu.example.pingpong.common;

import java.util.List;

/** 统一分页响应：{list,total,page,pageSize}（A07 §2.1）。 */
public record PageData<T>(List<T> list, long total, int page, int pageSize) {}
