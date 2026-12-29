package edu.example.pingpong.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("point_rules")
public class PointRule {
    @TableId(type = IdType.AUTO)
    private Long id;
    private String version;
    private Integer winPoints;
    private Integer losePoints;
    private Integer walkoverPoints;
    private Integer isActive;
    private Long createdBy;
    private LocalDateTime createdAt;
}
