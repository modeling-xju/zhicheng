package edu.example.pingpong.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("match_results")
public class MatchResult {
    @TableId(type = IdType.AUTO)
    private Long id;
    private Long eventId;
    private Long registrationId;
    private String round;
    private Long opponentRegistrationId;
    private Integer scoreA;
    private Integer scoreB;
    private String result;
    private Integer activeFlag;
    private String idempotencyKey;
    private Long recordedBy;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
