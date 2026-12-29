package edu.example.pingpong.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("rankings")
public class Ranking {
    @TableId(type = IdType.AUTO)
    private Long id;
    private Long eventId;
    private Long userId;
    private Integer points;
    private Integer rankNo;
    private String ruleVersion;
    private LocalDateTime calculatedAt;
    private LocalDateTime createdAt;
}
